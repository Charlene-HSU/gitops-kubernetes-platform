"""Offline sandbox tests against the real repository content.

These tests need only Python and PyYAML. They do not contact a cluster, fetch
charts or call kubectl/helm. They simulate what Argo CD would do with the
committed files (root directory source, sync waves, namespace ownership, the
Application health Lua) and guard against drift between pins and docs.
They do not replace `scripts/validate.py --render` or testing on the Arch host.
"""
import contextlib
import copy
import functools
import importlib.util
import io
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('validate', ROOT / 'scripts/validate.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

GIT_URL = v.REPOSITORY_URL
YAML_SUFFIXES = ('.yaml', '.yml', '.yaml.example', '.yml.example')
POLICY = {'automated': {'selfHeal': True, 'prune': False}}
K3S_OWNED_NAMESPACES = {'kube-system'}


def require(condition, message):
    """Like assert, but not stripped by python -O."""
    if not condition:
        raise AssertionError(message)


def load(relative):
    return v.load_yaml((ROOT / relative).read_text())


def existing_repository_files():
    """Tracked or untracked non-ignored files that exist in the working tree."""
    return [f for f in v.repository_files(ROOT) if (ROOT / f).is_file()]


def root_app():
    return load('bootstrap/root-app.yaml')[0]


@functools.lru_cache(maxsize=None)
def _root_source():
    source = root_app()['spec']['source']
    directory = ROOT / source['path']
    require(source['directory'] == {'recurse': False, 'include': '*.yaml'},
            'root directory source changed; update the simulation')
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.match('*.yaml'))
    apps = []
    for path in files:
        for doc in v.load_yaml(path.read_text()):
            apps.append((path.relative_to(ROOT).as_posix(), doc))
    return apps


def simulate_root_source():
    """Mimic Argo CD directory source: non-recursive, include '*.yaml'. Returns copies."""
    return copy.deepcopy(_root_source())


def sources(app):
    return app['spec'].get('sources') or [app['spec']['source']]


def kustomize_resources(path):
    """Resolve local resources and components of a Kustomization (no remote, no generators)."""
    kustomization = yaml.safe_load((path / 'kustomization.yaml').read_text())
    docs = []
    for resource in kustomization.get('resources', []) + kustomization.get('components', []):
        if re.match(r'^https?://', resource):
            continue
        target = v.local_path(ROOT, (path / resource).relative_to(ROOT).as_posix())
        if target.is_dir():
            docs.extend(kustomize_resources(target))
        else:
            docs.extend(v.load_yaml(target.read_text()))
    return docs


def manifests_of(app):
    docs = []
    for source in sources(app):
        if source.get('path'):
            docs.extend(kustomize_resources(ROOT / source['path']))
    return docs


def wave(doc):
    return int(doc.get('metadata', {}).get('annotations', {}).get('argocd.argoproj.io/sync-wave', 0))


# --- Minimal Lua runner for the Application health check -------------------
def lua_value(value):
    if isinstance(value, dict):
        return LuaTable(value)
    if isinstance(value, list):
        return LuaList(value)
    return value


class LuaTable:
    """Lua-like table: missing fields are nil (None).

    Not a dict subclass, so Lua fields named `items`, `keys`, `get` and so on
    are never shadowed by Python methods.
    """
    def __init__(self, data=None):
        object.__setattr__(self, '_fields', dict(data or {}))

    def __getattr__(self, name):
        return lua_value(self._fields.get(name))

    def __setattr__(self, name, value):
        self._fields[name] = value


class LuaList:
    """Lua array: 1-based indexing, `#` length; out of range is nil."""
    def __init__(self, items):
        self._items = list(items)

    def __getitem__(self, index):
        if not isinstance(index, int) or isinstance(index, bool):
            raise AssertionError('Lua array index must be an integer')
        return lua_value(self._items[index - 1]) if 1 <= index <= len(self._items) else None

    def __len__(self):
        return len(self._items)


LUA_STATEMENTS = [
    (re.compile(r'local function (\w+)\(([\w, ]*)\)'), lambda m: (f'def {m[1]}({m[2]}):', 1)),
    (re.compile(r'if (.+) then'), lambda m: (f'if {expr(m[1])}:', 1)),
    (re.compile(r'for (\w+) = (.+), (.+) do'), lambda m: (f'for {m[1]} in range({expr(m[2])}, ({expr(m[3])}) + 1):', 1)),
    (re.compile(r'return(?: (.+))?'), lambda m: (f'return {expr(m[1])}' if m[1] else 'return', 0)),
    (re.compile(r'(?:local )?([\w.]+) = (.+)'), lambda m: (f'{m[1]} = {expr(m[2])}', 0)),
]


def expr(text):
    """Translate a Lua expression; string literals are kept verbatim."""
    if text.strip() == '{}':
        return 'LuaTable()'
    parts = re.split(r'("[^"]*")', text)
    for i in range(0, len(parts), 2):
        code = parts[i]
        if re.search(r'\.\.|\bfunction\b|\{|\}|:', code):
            raise AssertionError(f'unsupported Lua expression: {text}')
        code = code.replace('~=', '!=')
        code = re.sub(r'\bnil\b', 'None', code)
        code = re.sub(r'\btrue\b', 'True', code)
        code = re.sub(r'\bfalse\b', 'False', code)
        code = re.sub(r'#([\w.]+(?:\[\w+\])?)', r'len(\1)', code)
        parts[i] = code
    return ''.join(parts)


def run_health_lua(script, obj):
    """Translate the restricted Lua subset used by the health check to Python and run it.

    Supported: local/plain assignment, `if ... then`, `else`, numeric `for`,
    `local function`, `return`, `and`/`or`/`not`, `==`/`~=`, `#`, nil/true/false.
    Anything else fails the test instead of being guessed.
    """
    lines, depth = [], 1
    for raw in script.strip().splitlines():
        line = raw.strip()
        if not line or line.startswith('--'):
            continue
        if line == 'end':
            depth -= 1
            require(depth >= 1, 'unbalanced end')
            continue
        if line == 'else':
            lines.append('    ' * (depth - 1) + 'else:')
            continue
        for pattern, translate in LUA_STATEMENTS:
            match = pattern.fullmatch(line)
            if match:
                code, opens = translate(match)
                lines.append('    ' * depth + code)
                depth += opens
                break
        else:
            raise AssertionError(f'unsupported Lua construct: {line}')
    require(depth == 1, 'unbalanced if/for/function and end')
    code = 'def health(obj):\n' + '\n'.join(lines)
    scope = {'LuaTable': LuaTable, 'len': len, 'range': range}
    exec(compile(code, 'health.lua', 'exec'), scope)
    return scope['health'](lua_value(obj))


class RootAndChildren(unittest.TestCase):
    def test_root_application_is_safe_entry_point(self):
        app = root_app()
        self.assertEqual(app['metadata']['name'], 'root')
        self.assertEqual(app['metadata']['namespace'], 'argocd')
        self.assertNotIn('finalizers', app['metadata'], 'deleting root must not cascade')
        self.assertEqual(app['spec']['source']['repoURL'], GIT_URL)
        self.assertEqual(app['spec']['source']['targetRevision'], 'main')
        self.assertEqual(app['spec']['syncPolicy'], POLICY)

    def test_root_source_yields_only_child_applications(self):
        apps = simulate_root_source()
        self.assertGreaterEqual(len(apps), 2)
        for relative, doc in apps:
            with self.subTest(file=relative):
                self.assertEqual(doc['kind'], 'Application')
                self.assertEqual(doc['metadata']['namespace'], 'argocd')
                v.check_application(doc, relative)
        names = [doc['metadata']['name'] for _, doc in apps]
        self.assertEqual(len(names), len(set(names)), 'duplicate Application names')
        self.assertFalse(any(path.endswith('README.md') for path, _ in apps))

    def test_expected_platform_children_exist(self):
        names = {doc['metadata']['name']: doc for _, doc in simulate_root_source()}
        self.assertIn('traefik', names)
        self.assertIn('sealed-secrets', names)
        for name in ('traefik', 'sealed-secrets'):
            self.assertEqual(wave(names[name]), -1)

    def test_every_child_uses_decided_policy_and_repository(self):
        for relative, app in simulate_root_source():
            with self.subTest(file=relative):
                policy = app['spec']['syncPolicy']
                self.assertEqual(policy['automated'], POLICY['automated'])
                self.assertNotIn('CreateNamespace=true', policy.get('syncOptions', []))
                for source in sources(app):
                    if not source.get('chart'):
                        self.assertEqual(source['repoURL'], GIT_URL)
                        self.assertEqual(source['targetRevision'], 'main')

    def test_chart_value_files_and_paths_exist(self):
        for relative, app in simulate_root_source():
            for source in sources(app):
                with self.subTest(file=relative, source=source.get('chart') or source.get('path')):
                    for value in source.get('helm', {}).get('valueFiles', []):
                        self.assertTrue(value.startswith('$values/'))
                        self.assertTrue((ROOT / value[len('$values/'):]).is_file())
                    if source.get('path'):
                        self.assertTrue((ROOT / source['path'] / 'kustomization.yaml').is_file())


class SyncOrdering(unittest.TestCase):
    def test_waves_follow_platform_then_services(self):
        for relative, app in simulate_root_source():
            with self.subTest(file=relative):
                name = Path(relative).name
                expected = {1} if name.startswith('app-') else {-1, 0}
                self.assertIn(wave(app), expected)

    def test_crd_providers_precede_crd_consumers(self):
        """Apps using another Application's CRDs must be in a later wave than their provider."""
        providers = {'bitnami.com': 'sealed-secrets', 'traefik.io': 'traefik',
                     'cert-manager.io': 'cert-manager', 'postgresql.cnpg.io': 'cloudnative-pg',
                     'barmancloud.cnpg.io': 'cloudnative-pg'}
        apps = {doc['metadata']['name']: doc for _, doc in simulate_root_source()}
        for name, app in apps.items():
            for doc in manifests_of(app):
                group = doc.get('apiVersion', '').split('/')[0]
                provider = providers.get(group)
                if provider and provider != name:
                    with self.subTest(app=name, kind=doc['kind']):
                        self.assertGreater(wave(app), wave(apps[provider]))
                        options = app['spec']['syncPolicy'].get('syncOptions', [])
                        self.assertIn('SkipDryRunOnMissingResource=true', options)
                        self.assertIn('retry', app['spec']['syncPolicy'])

    def test_namespace_manifests_sync_first_inside_application(self):
        for relative, app in simulate_root_source():
            for doc in manifests_of(app):
                if doc['kind'] == 'Namespace':
                    with self.subTest(file=relative):
                        self.assertEqual(wave(doc), -1)


class NamespaceOwnership(unittest.TestCase):
    def test_each_destination_namespace_has_exactly_one_owner(self):
        owners = {}
        for relative, app in simulate_root_source():
            for doc in manifests_of(app):
                if doc['kind'] == 'Namespace':
                    owners.setdefault(doc['metadata']['name'], []).append(relative)
        for name, files in owners.items():
            self.assertEqual(len(files), 1, f'namespace {name} owned by {files}')
        for relative, app in simulate_root_source():
            namespace = app['spec']['destination']['namespace']
            with self.subTest(file=relative, namespace=namespace):
                if namespace in K3S_OWNED_NAMESPACES:
                    self.assertNotIn(namespace, owners, 'K3s-owned namespace must not be managed')
                else:
                    self.assertEqual(owners.get(namespace), [relative])

    def test_argocd_namespace_comes_from_bootstrap(self):
        docs = kustomize_resources(ROOT / 'bootstrap/argocd')
        self.assertIn(('Namespace', 'argocd'), [(d['kind'], d['metadata']['name']) for d in docs])


class ArgoBootstrap(unittest.TestCase):
    def setUp(self):
        self.kustomization = load('bootstrap/argocd/kustomization.yaml')[0]
        self.patch = load('bootstrap/argocd/argocd-cm-patch.yaml')[0]

    def test_install_manifest_is_pinned(self):
        remote = [r for r in self.kustomization['resources'] if r.startswith('https://')]
        self.assertEqual(len(remote), 1)
        match = re.fullmatch(r'https://raw\.githubusercontent\.com/argoproj/argo-cd/(v\d+\.\d+\.\d+)/manifests/install\.yaml',
                             remote[0])
        self.assertIsNotNone(match, 'install manifest must use an exact release tag')
        self.assertEqual(self.kustomization['namespace'], 'argocd')

    def test_patch_targets_argocd_cm(self):
        self.assertEqual([p['path'] for p in self.kustomization['patches']], ['argocd-cm-patch.yaml'])
        self.assertEqual((self.patch['kind'], self.patch['metadata']['name']), ('ConfigMap', 'argocd-cm'))
        self.assertEqual(self.patch['data']['application.resourceTrackingMethod'], 'annotation')


class ApplicationHealthLua(unittest.TestCase):
    SPEC = {'sources': [{'repoURL': 'https://charts.invalid', 'chart': 'demo', 'targetRevision': '2.0.0'},
                        {'repoURL': GIT_URL, 'targetRevision': 'main', 'ref': 'values'}],
            'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'}}

    def setUp(self):
        patch = load('bootstrap/argocd/argocd-cm-patch.yaml')[0]
        self.script = patch['data']['resource.customizations.health.argoproj.io_Application']

    def app(self, health='Healthy', sync='Synced', compared=None, operation_state=None,
            operation=None, resources=None, message=None):
        compared = copy.deepcopy(self.SPEC) if compared is None else compared
        status = {'sync': {'status': sync, 'comparedTo': compared}}
        if health is not None:
            status['health'] = {'status': health, **({'message': message} if message else {})}
        if operation_state is not None:
            status['operationState'] = {'phase': operation_state}
        if resources is not None:
            status['resources'] = resources
        obj = {'spec': copy.deepcopy(self.SPEC), 'status': status}
        if operation is not None:
            obj['operation'] = operation
        return run_health_lua(self.script, obj)

    def test_current_synced_and_healthy_is_healthy(self):
        result = self.app(operation_state='Succeeded')
        self.assertEqual(result.status, 'Healthy')

    def test_no_status_is_progressing(self):
        self.assertEqual(run_health_lua(self.script, {'spec': self.SPEC}).status, 'Progressing')

    def test_empty_compared_source_of_multi_source_app_is_ignored(self):
        compared = copy.deepcopy(self.SPEC)
        compared['source'] = {'repoURL': ''}
        self.assertEqual(self.app(compared=compared).status, 'Healthy')

    def test_single_source_app_is_compared(self):
        spec = {'source': {'repoURL': GIT_URL, 'targetRevision': 'main', 'path': 'apps/demo'},
                'destination': self.SPEC['destination']}
        status = {'health': {'status': 'Healthy'}, 'sync': {'status': 'Synced', 'comparedTo': copy.deepcopy(spec)}}
        self.assertEqual(run_health_lua(self.script, {'spec': spec, 'status': status}).status, 'Healthy')
        status['sync']['comparedTo']['source']['path'] = 'apps/old'
        self.assertEqual(run_health_lua(self.script, {'spec': spec, 'status': status}).status, 'Progressing')

    def test_stale_status_for_previous_chart_version_is_not_healthy(self):
        """Codex review: spec moved to 2.0.0 but status still describes 1.0.0 as Synced/Healthy."""
        stale = copy.deepcopy(self.SPEC)
        stale['sources'][0]['targetRevision'] = '1.0.0'
        result = self.app(compared=stale)
        self.assertEqual(result.status, 'Progressing')
        self.assertIn('current spec', result.message)

    def test_changed_destination_is_not_healthy(self):
        stale = copy.deepcopy(self.SPEC)
        stale['destination']['namespace'] = 'old'
        self.assertEqual(self.app(compared=stale).status, 'Progressing')

    def test_added_source_is_not_healthy(self):
        stale = copy.deepcopy(self.SPEC)
        stale['sources'] = stale['sources'][:1]
        self.assertEqual(self.app(compared=stale).status, 'Progressing')

    def test_running_or_requested_operation_is_not_healthy(self):
        self.assertEqual(self.app(operation_state='Running').status, 'Progressing')
        self.assertEqual(self.app(operation_state='Terminating').status, 'Progressing')
        self.assertEqual(self.app(operation={'sync': {}}).status, 'Progressing')

    def test_failed_operation_is_degraded(self):
        for phase in ('Failed', 'Error'):
            with self.subTest(phase=phase):
                self.assertEqual(self.app(operation_state=phase).status, 'Degraded')

    def test_missing_comparison_is_not_healthy(self):
        obj = {'spec': self.SPEC, 'status': {'health': {'status': 'Healthy'}, 'sync': {'status': 'Synced'}}}
        self.assertEqual(run_health_lua(self.script, obj).status, 'Progressing')

    def test_out_of_sync_child_blocks_the_wave(self):
        resources = [{'kind': 'Deployment', 'status': 'OutOfSync'}]
        result = self.app(sync='OutOfSync', resources=resources)
        self.assertEqual(result.status, 'Progressing')
        self.assertIn('sync', result.message)
        self.assertEqual(self.app(sync='OutOfSync').status, 'Progressing')
        self.assertEqual(self.app(sync='Unknown').status, 'Progressing')

    def test_leftovers_kept_by_disabled_prune_do_not_block(self):
        resources = [{'kind': 'Deployment', 'status': 'Synced'},
                     {'kind': 'ConfigMap', 'status': 'OutOfSync', 'requiresPruning': True}]
        self.assertEqual(self.app(sync='OutOfSync', resources=resources).status, 'Healthy')

    def test_degraded_child_keeps_status_and_message(self):
        result = self.app(health='Degraded', sync='OutOfSync', message='pod crash')
        self.assertEqual((result.status, result.message), ('Degraded', 'pod crash'))

    def test_missing_health_status_stays_progressing(self):
        self.assertEqual(self.app(health=None).status, 'Progressing')

    def test_runner_does_not_shadow_lua_fields(self):
        script = 'hs = {}\nhs.status = obj.status.items\nreturn hs'
        self.assertIsNone(run_health_lua(script, {'status': {}}).status)
        self.assertEqual(run_health_lua(script, {'status': {'items': 'x'}}).status, 'x')

    def test_runner_keeps_string_literals_verbatim(self):
        script = 'hs = {}\nhs.message = "vanilla nil ~= true #x"\nreturn hs'
        self.assertEqual(run_health_lua(script, {}).message, 'vanilla nil ~= true #x')

    def test_runner_rejects_unknown_constructs(self):
        for script in ('while true do\nend\nreturn hs', 'hs = {}\nhs.m = "a" .. "b"\nreturn hs',
                       'hs = {}\nif x then\nreturn hs'):
            with self.subTest(script=script):
                with self.assertRaises(AssertionError):
                    run_health_lua(script, {})


class ComponentValues(unittest.TestCase):
    def test_traefik_values_use_chart_v41_keys(self):
        values = load('platform/traefik/values.yaml')[0]
        self.assertNotIn('type', values['service'], 'chart v41 ignores service.type')
        self.assertEqual(values['service']['spec']['type'], 'LoadBalancer')
        self.assertIs(values['ingressClass']['isDefaultClass'], True)
        self.assertEqual(values['ingressClass']['name'], 'traefik')
        self.assertIs(values['ingressRoute']['dashboard']['enabled'], False)

    def test_sealed_secrets_matches_kubeseal_defaults(self):
        values = load('platform/sealed-secrets/values.yaml')[0]
        app = load('applications/platform-sealed-secrets.yaml')[0]
        self.assertEqual(values['fullnameOverride'], 'sealed-secrets-controller')
        self.assertEqual(app['spec']['destination']['namespace'], 'kube-system')
        self.assertEqual(len(sources(app)), 2, 'no extra/ source: kube-system is K3s-owned')


class VersionConsistency(unittest.TestCase):
    def pins(self):
        apps = {doc['metadata']['name']: doc for _, doc in simulate_root_source()}
        chart = {name: next(s['targetRevision'] for s in sources(app) if s.get('chart'))
                 for name, app in apps.items() if any(s.get('chart') for s in sources(app))}
        argocd = re.search(r'argo-cd/(v[\d.]+)/', (ROOT / 'bootstrap/argocd/kustomization.yaml').read_text()).group(1)
        k3s = (ROOT / 'bootstrap/k3s/VERSION').read_text().strip()
        return {'k3s': k3s, 'argocd': argocd, **chart}

    def test_k3s_is_supported_line(self):
        major, minor = map(int, re.match(r'v(\d+)\.(\d+)\.', self.pins()['k3s']).groups())
        self.assertGreaterEqual((major, minor), (1, 35), '1.34 and older are past upstream support')

    def test_documents_match_pinned_versions(self):
        pins = self.pins()
        for document in ('AGENTS.md', 'bootstrap/README.md'):
            text = (ROOT / document).read_text()
            for name, version in pins.items():
                with self.subTest(document=document, component=name):
                    self.assertIn(f'`{version}', text)


class TemplatesStayCompliant(unittest.TestCase):
    def fill(self, relative):
        text = (ROOT / relative).read_text()
        replacements = {'REPLACE_EXACT_CHART_VERSION': '1.2.3', 'REPLACE_CHART_REPOSITORY_URL': 'https://charts.invalid',
                        'REPLACE_IMAGE_WITH_DIGEST': 'registry.invalid/demo@sha256:' + 'a' * 64}
        for key, value in replacements.items():
            text = text.replace(key, value)
        return v.load_yaml(re.sub(r'REPLACE_[A-Z_]+', 'demo', text))

    def test_application_templates_pass_policy_once_filled(self):
        cases = {'docs/templates/applications/kustomize.yaml.example': 'applications/app-demo.yaml',
                 'docs/templates/applications/helm.yaml.example': 'applications/platform-demo.yaml'}
        for template, target in cases.items():
            with self.subTest(template=template):
                v.check_application(self.fill(template)[0], target)

    def test_service_template_kustomization_passes_generator_rules(self):
        v.check_kustomization(self.fill('docs/templates/service/kustomization.yaml.example')[0])

    def test_service_template_lists_existing_files_with_namespace_first(self):
        directory = ROOT / 'docs/templates/service'
        kustomization = self.fill('docs/templates/service/kustomization.yaml.example')[0]
        self.assertEqual(kustomization['resources'][0], 'namespace.yaml')
        for resource in kustomization['resources']:
            self.assertTrue((directory / f'{resource}.example').is_file(), resource)
        self.assertEqual(wave(self.fill('docs/templates/service/namespace.yaml.example')[0]), -1)
        v.check_resources(self.fill('docs/templates/service/deployment.yaml.example'))
        v.check_pod_security(self.fill('docs/templates/service/deployment.yaml.example'))
        v.check_pod_security(self.fill('docs/templates/service/namespace.yaml.example'))


HOST_PLACEHOLDER = v.PLACEHOLDER_HOST
DNS_NAME = v.DNS_NAME


def apply_replacements(component_dir, docs):
    """Emulate the Kustomize replacements used by components/hostnames."""
    component = yaml.safe_load((component_dir / 'kustomization.yaml').read_text())
    pool = copy.deepcopy(list(docs))
    for resource in component['resources']:
        pool.extend(v.load_yaml((component_dir / resource).read_text()))
    for replacement in component['replacements']:
        src = replacement['source']
        source = next(d for d in pool if d['kind'] == src['kind'] and d['metadata']['name'] == src['name'])
        value = source
        for part in src['fieldPath'].split('.'):
            value = value[part]
        for target in replacement['targets']:
            for doc in pool:
                if doc['kind'] == target['select']['kind'] and doc['metadata']['name'] == target['select']['name']:
                    for field in target['fieldPaths']:
                        *parents, last = [int(p) if p.isdigit() else p for p in field.split('.')]
                        node = doc
                        for part in parents:
                            node = node[part]
                        node[last] = value
    local = 'config.kubernetes.io/local-config'
    return [d for d in pool if d.get('metadata', {}).get('annotations', {}).get(local) != 'true']


class Hostnames(unittest.TestCase):
    directory = ROOT / 'components/hostnames'

    def setUp(self):
        self.component = yaml.safe_load((self.directory / 'kustomization.yaml').read_text())
        self.config = v.load_yaml((self.directory / 'hostnames.yaml').read_text())[0]

    def test_component_shape(self):
        self.assertEqual(self.component['kind'], 'Component')
        self.assertEqual(self.config['metadata']['annotations']['config.kubernetes.io/local-config'], 'true')

    def test_every_key_has_exactly_one_replacement_to_the_matching_ingress(self):
        keys = set(self.config['data'])
        targets = {}
        for replacement in self.component['replacements']:
            key = replacement['source']['fieldPath'].removeprefix('data.')
            self.assertIn(key, keys)
            for target in replacement['targets']:
                self.assertEqual(target['select'], {'kind': 'Ingress', 'name': key})
                self.assertIn('spec.rules.0.host', target['fieldPaths'])
            targets[key] = targets.get(key, 0) + 1
        self.assertEqual(targets, {key: 1 for key in keys})

    def test_component_passes_validator_rules(self):
        """Values, uniqueness and wiring are enforced by validate.py itself; run the same code."""
        self.assertEqual(v.load_hostnames(ROOT), self.config['data'])

    def test_routes_in_sources_use_placeholder_and_component(self):
        """Every Kustomize source with a route uses one placeholder rule and the component."""
        for kustomization in sorted([*(ROOT / 'apps').rglob('kustomization.yaml'),
                                     *(ROOT / 'platform').rglob('kustomization.yaml')]):
            docs = kustomize_resources(kustomization.parent)
            routes = [d for d in docs if d.get('kind') in v.ROUTE_KINDS]
            if not routes:
                continue
            with self.subTest(source=kustomization.parent.relative_to(ROOT).as_posix()):
                declared = yaml.safe_load(kustomization.read_text()).get('components', [])
                resolved = {(kustomization.parent / c).resolve() for c in declared}
                self.assertIn(self.directory.resolve(), resolved)
                for route in routes:
                    v.check_source_route(route)
                    self.assertIn(route['metadata']['name'], self.config['data'],
                                  'Ingress must be named after its hostnames key')

    def test_replacement_fills_template_ingress(self):
        text = (ROOT / 'docs/templates/service/ingress.yaml.example').read_text()
        ingress = v.load_yaml(text.replace('REPLACE_SERVICE_NAME', 'web'))[0]
        self.assertEqual(ingress['spec']['rules'][0]['host'], HOST_PLACEHOLDER)
        rendered = apply_replacements(self.directory, [ingress])
        self.assertEqual([d['kind'] for d in rendered], ['Ingress'], 'local-config ConfigMap must not deploy')
        self.assertEqual(rendered[0]['spec']['rules'][0]['host'], self.config['data']['web'])

    def test_no_real_hostname_in_manifests_outside_the_component(self):
        """Hostnames must not drift into manifests, values or templates (Markdown may mention them)."""
        values = set(self.config['data'].values())
        for relative in existing_repository_files():
            if relative.startswith('components/hostnames/') or not relative.endswith(YAML_SUFFIXES):
                continue
            text = (ROOT / relative).read_text()
            for value in values:
                with self.subTest(file=relative, host=value):
                    self.assertNotIn(value, text)


class ServiceSlots(unittest.TestCase):
    def test_reserved_slots_exist(self):
        for name in ('web', 'mcp'):
            with self.subTest(service=name):
                self.assertTrue((ROOT / f'apps/{name}/README.md').is_file())

    def test_registered_services_have_kustomize_or_helm_inputs(self):
        for relative, _ in simulate_root_source():
            name = Path(relative).stem
            if name.startswith('app-'):
                directory = ROOT / 'apps' / name.removeprefix('app-')
                with self.subTest(service=name):
                    self.assertTrue((directory / 'kustomization.yaml').is_file()
                                    or (directory / 'values.yaml').is_file())


class NoSecretsInGit(unittest.TestCase):
    def test_registry_template_has_no_active_credentials(self):
        docs = load('bootstrap/k3s/registries.yaml.example')
        self.assertEqual(docs, [{}])

    def test_k3s_config_disables_packaged_traefik(self):
        self.assertIn('traefik', load('bootstrap/k3s/config.yaml.example')[0]['disable'])

    def test_k3s_config_encrypts_secrets_at_rest(self):
        self.assertIs(load('bootstrap/k3s/config.yaml.example')[0].get('secrets-encryption'), True)

    def test_real_registry_and_kubeconfig_files_are_ignored(self):
        for path in ('bootstrap/k3s/registries.yaml', 'kubeconfig', 'id_ed25519', '.env'):
            with self.subTest(path=path):
                result = subprocess.run(['git', 'check-ignore', '-q', path], cwd=ROOT)
                self.assertEqual(result.returncode, 0)
        result = subprocess.run(['git', 'check-ignore', '-q', 'bootstrap/k3s/registries.yaml.example'], cwd=ROOT)
        self.assertEqual(result.returncode, 1, 'the template must stay trackable')

    def test_no_plain_secret_resources_in_active_yaml(self):
        for relative in existing_repository_files():
            if relative.endswith(('.yaml', '.yml')):
                with self.subTest(file=relative):
                    v.check_resources(v.load_yaml((ROOT / relative).read_text()))


if __name__ == '__main__':
    unittest.main()


# --- render() pipeline with external tools replaced -----------------------
def emulate_kustomize(path):
    """Local resources + components, component replacements, namespace, local-config removal."""
    kustomization = yaml.safe_load((path / 'kustomization.yaml').read_text())
    docs = []
    for resource in kustomization.get('resources', []):
        if re.match(r'^https?://', resource):
            continue  # remote upstream manifests are out of scope offline
        target = (path / resource).resolve()
        docs.extend(emulate_kustomize(target) if target.is_dir() else v.load_yaml(target.read_text()))
    for component in kustomization.get('components', []):
        docs = apply_replacements((path / component).resolve(), docs)
    namespace = kustomization.get('namespace')
    for doc in docs:
        if namespace and doc.get('kind') != 'Namespace':
            doc.setdefault('metadata', {})['namespace'] = namespace
    return docs


def fake_command(args, root, stdin=None):
    tool = args[0]
    if tool in ('yamllint', 'kubeconform'):
        return ''
    if tool == 'kubectl' and args[1] == 'kustomize':
        return yaml.safe_dump_all(emulate_kustomize(Path(args[2])))
    if tool == 'helm':
        return ''  # chart output is not available offline
    raise AssertionError(f'unexpected tool {tool}')


def sandbox_render(root):
    failures, applications, version = v.structural(root)
    if failures:
        raise v.Invalid('; '.join(failures))
    with unittest.mock.patch.object(v.shutil, 'which', return_value='/sandbox/tool'), \
            unittest.mock.patch.object(v, 'command', side_effect=fake_command), \
            contextlib.redirect_stdout(io.StringIO()):
        return v.render(root, applications, version)


class RenderPipelineSandbox(unittest.TestCase):
    """Runs validate.render() on real files; only kubectl/helm/kubeconform are faked."""

    def test_repository_renders(self):
        self.assertGreaterEqual(sandbox_render(ROOT), 1)

    def copy_repo(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        target = directory / 'repo'
        shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns('.git', 'Desktop', '.idea', '__pycache__'))
        subprocess.run(['git', 'init', '-q'], cwd=target, check=True)
        subprocess.run(['git', 'remote', 'add', 'origin', v.REPOSITORY_URL], cwd=target, check=True)
        return target

    def write(self, root, files):
        for relative, text in files.items():
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            (root / relative).write_text(text)

    INGRESS = ('apiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata:\n  name: {name}\nspec:\n'
               '  rules:\n    - host: ' + v.PLACEHOLDER_HOST + '\n')
    WITH_COMPONENT = 'resources:\n{resources}components:\n  - ../../components/hostnames\n'

    def assert_render_fails(self, files, message):
        root = self.copy_repo()
        self.write(root, files)
        with self.assertRaisesRegex(v.Invalid, message):
            sandbox_render(root)

    def test_mcp_route_from_another_directory_is_rejected(self):
        self.assert_render_fails({
            'apps/shared/ingress-mcp.yaml': self.INGRESS.format(name='mcp'),
            'apps/mcp/kustomization.yaml': self.WITH_COMPONENT.format(resources='  - ../shared/ingress-mcp.yaml\n'),
        }, 'LAN-only')

    def test_mcp_hostname_borrowed_by_another_service_is_rejected(self):
        self.assert_render_fails({
            'apps/web/ingress.yaml': self.INGRESS.format(name='mcp'),
            'apps/web/kustomization.yaml': self.WITH_COMPONENT.format(resources='  - ingress.yaml\n'),
        }, 'not its own')

    def test_list_wrapped_mcp_route_is_rejected_after_render(self):
        wrapped = ('apiVersion: v1\nkind: List\nitems:\n  - apiVersion: networking.k8s.io/v1\n    kind: Ingress\n'
                   '    metadata:\n      name: mcp\n    spec:\n      rules:\n        - host: ' + v.PLACEHOLDER_HOST + '\n')
        self.assert_render_fails({
            'apps/shared/routes.yaml': wrapped,
            'apps/mcp/kustomization.yaml': self.WITH_COMPONENT.format(resources='  - ../shared/routes.yaml\n'),
        }, 'LAN-only')

    def test_ingress_without_component_keeps_placeholder_and_fails(self):
        self.assert_render_fails({
            'apps/web/ingress.yaml': self.INGRESS.format(name='web'),
            'apps/web/kustomization.yaml': 'resources:\n  - ingress.yaml\n',
        }, 'placeholder')

    def test_prepared_web_ingress_renders_but_cannot_be_registered(self):
        root = self.copy_repo()
        # Simulate a service whose domain is still undecided, whatever web uses today.
        hostnames = root / v.HOSTNAMES
        hostnames.write_text(re.sub(r'(?m)^  web: .*$', '  web: www.example.invalid', hostnames.read_text()))
        (root / 'applications/app-web.yaml').unlink(missing_ok=True)
        self.write(root, {
            'apps/web/ingress.yaml': self.INGRESS.format(name='web'),
            'apps/web/kustomization.yaml': self.WITH_COMPONENT.format(resources='  - ingress.yaml\n'),
        })
        sandbox_render(root)  # unregistered: an undecided .invalid domain is allowed
        template = (ROOT / 'docs/templates/applications/kustomize.yaml.example').read_text()
        (root / 'applications/app-web.yaml').write_text(template.replace('REPLACE_SERVICE_NAME', 'web'))
        with self.assertRaisesRegex(v.Invalid, 'undecided'):
            sandbox_render(root)
