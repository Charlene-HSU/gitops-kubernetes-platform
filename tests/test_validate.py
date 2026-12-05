"""Regression checks for failures that could otherwise falsely approve a deploy."""
import importlib.util
import subprocess
import tempfile
import unittest

import yaml
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('validate', Path(__file__).parents[1] / 'scripts/validate.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ValidationTests(unittest.TestCase):
    def test_duplicate_mapping_does_not_silently_override(self):
        with self.assertRaises(v.Invalid):
            v.load_yaml('spec:\n  replicas: 1\n  replicas: 9\n')

    def test_parser_error_does_not_echo_secret_content(self):
        with self.assertRaises(v.Invalid) as caught:
            v.load_yaml('private: [DO_NOT_ECHO')
        self.assertNotIn('DO_NOT_ECHO', str(caught.exception))

    def test_nested_secret_data_and_pull_secrets_are_rejected(self):
        cases = [
            {'kind': 'Secret', 'stringData': {'password': 'DO_NOT_ECHO'}},
            {'kind': 'List', 'items': [{'kind': 'Secret', 'data': {'password': 'DO_NOT_ECHO'}}]},
            {'spec': {'template': {'spec': {'imagePullSecrets': [{'name': 'credentials'}]}}}},
        ]
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(v.Invalid) as caught:
                    v.check_resources([value])
                self.assertNotIn('DO_NOT_ECHO', str(caught.exception))

    def test_crd_schema_describing_pull_secrets_is_allowed(self):
        crd = {'kind': 'CustomResourceDefinition', 'spec': {'versions': [{'schema': {'openAPIV3Schema': {
            'properties': {'imagePullSecrets': {'type': 'array'}, 'image': {'type': 'string'}}}}}]}}
        v.check_resources([crd])
        with self.assertRaises(v.Invalid):
            v.check_resources([{**crd, 'kind': 'Deployment'}])

    def test_registry_port_is_not_mistaken_for_image_tag(self):
        self.assertFalse(v.image_pinned('registry.invalid:5000/demo'))
        self.assertFalse(v.image_pinned('registry.invalid:5000/demo:latest'))
        self.assertTrue(v.image_pinned('registry.invalid:5000/demo:1.2.3'))
        self.assertTrue(v.image_pinned('demo@sha256:' + 'a' * 64))
        self.assertFalse(v.image_pinned('demo@sha256:abc'))

    def test_values_path_cannot_escape_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(v.Invalid):
                v.local_path(root, '../private.yaml')

    def test_helm_uses_same_release_values_version_and_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'values.yaml').write_text('{}\n')
            source = {'chart': 'demo', 'repoURL': 'https://charts.invalid', 'targetRevision': '1.2.3',
                      'helm': {'releaseName': 'release', 'valueFiles': ['$values/values.yaml']}}
            app = {'metadata': {'name': 'demo'}, 'spec': {'sources': [source, {'ref': 'values'}],
                                                        'destination': {'namespace': 'target'}}}
            args = v.chart_command(root, app, source)
            self.assertEqual(args[:4], ['helm', 'template', 'release', 'demo'])
            self.assertIn(str((root / 'values.yaml').resolve()), args)
            self.assertEqual(args[args.index('--version') + 1], '1.2.3')
            self.assertEqual(args[args.index('--namespace') + 1], 'target')
            source['helm']['parameters'] = [{'name': 'x', 'value': 'y'}]
            with self.assertRaises(v.Invalid):
                v.chart_command(root, app, source)

    def test_missing_tool_cannot_pass_full_validation(self):
        with patch.object(v.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(v.Invalid, 'missing tool: yamllint'):
                v.render(Path('.'), [], '1.35.9')

    def test_failed_renderer_stops_before_schema_validation(self):
        with patch.object(v.subprocess, 'run') as run:
            run.return_value.returncode = 1
            run.return_value.stderr = 'DO_NOT_ECHO'
            with self.assertRaises(v.Invalid) as caught:
                v.command(['helm', 'template'], Path('.'))
            self.assertNotIn('DO_NOT_ECHO', str(caught.exception))

    def test_sync_policy_and_namespace_decisions_are_enforced(self):
        def app(policy):
            return {'metadata': {'name': 'demo'}, 'spec': {
                'source': {'repoURL': v.REPOSITORY_URL, 'targetRevision': 'main', 'path': 'x'},
                'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'},
                'syncPolicy': policy}}
        bad = [
            None,
            {'automated': {'prune': False}},
            {'automated': {'selfHeal': True}},
            {'automated': {'selfHeal': True, 'prune': True}},
            {'automated': {'selfHeal': True, 'prune': False}, 'syncOptions': ['CreateNamespace=true']},
        ]
        for policy in bad:
            with self.subTest(policy=policy):
                with self.assertRaises(v.Invalid):
                    v.check_application(app(policy), 'bootstrap/root-app.yaml')
        v.check_application(app({'automated': {'selfHeal': True, 'prune': False}}), 'bootstrap/root-app.yaml')

    def test_child_requires_finalizer_and_service_wave(self):
        app = {'kind': 'Application', 'metadata': {'name': 'demo'}, 'spec': {
            'source': {'repoURL': v.REPOSITORY_URL, 'targetRevision': 'main', 'path': 'apps/demo'},
            'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'},
            'syncPolicy': {'automated': {'selfHeal': True, 'prune': False}}}}
        with self.assertRaisesRegex(v.Invalid, 'finalizer'):
            v.check_application(app, 'applications/app-demo.yaml')
        app['metadata']['finalizers'] = ['resources-finalizer.argocd.argoproj.io']
        app['metadata']['annotations'] = {'argocd.argoproj.io/sync-wave': '-1'}
        with self.assertRaisesRegex(v.Invalid, 'sync wave'):
            v.check_application(app, 'applications/app-demo.yaml')
        app['metadata']['annotations']['argocd.argoproj.io/sync-wave'] = '1'
        v.check_application(app, 'applications/app-demo.yaml')

    def test_chart_range_is_rejected(self):
        app = {'metadata': {'name': 'demo'}, 'spec': {
            'sources': [{'repoURL': 'https://charts.invalid', 'chart': 'demo', 'targetRevision': '1.*'},
                        {'repoURL': v.REPOSITORY_URL, 'targetRevision': 'main', 'ref': 'values'}],
            'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'},
            'syncPolicy': {'automated': {'selfHeal': True, 'prune': False}}}}
        with self.assertRaisesRegex(v.Invalid, 'exact version'):
            v.check_application(app, 'bootstrap/root-app.yaml')

    def test_templates_parse_but_active_placeholders_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.35.9+k3s1\n')
            content = 'apiVersion: v1\nkind: Service\nmetadata:\n  name: REPLACE_SERVICE_NAME\n'
            for name in ('demo.yaml.example', 'demo.yaml'):
                (root / name).write_text(content)
            with patch.object(v, 'repository_files', return_value=['demo.yaml.example']):
                self.assertEqual(v.structural(root)[0], [])
            with patch.object(v, 'repository_files', return_value=['demo.yaml']):
                self.assertIn('unresolved placeholder', v.structural(root)[0][0])

    def test_oci_chart_uses_full_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'values.yaml').write_text('{}\n')
            source = {'repoURL': 'oci://registry.invalid/charts', 'chart': 'demo', 'targetRevision': '1.2.3',
                      'helm': {'valueFiles': ['$values/values.yaml']}}
            app = {'metadata': {'name': 'demo'}, 'spec': {'sources': [source, {'ref': 'values'}],
                                                        'destination': {'namespace': 'demo'}}}
            args = v.chart_command(root, app, source)
            self.assertEqual(args[3], 'oci://registry.invalid/charts/demo')
            self.assertNotIn('--repo', args)


    def write_hostnames(self, root, data, wire=None):
        """Write hostnames.yaml and a component wiring `wire` keys (default: all keys)."""
        (root / 'components/hostnames').mkdir(parents=True, exist_ok=True)
        body = ''.join(f'  {k}: {v}\n' for k, v in data.items())
        (root / v.HOSTNAMES).write_text(
            'kind: ConfigMap\nmetadata:\n  name: hostnames\n  annotations:\n'
            f'    config.kubernetes.io/local-config: "true"\ndata:\n{body}')
        replacements = [{'source': {'kind': 'ConfigMap', 'name': 'hostnames', 'fieldPath': f'data.{k}'},
                         'targets': [{'select': {'kind': 'Ingress', 'name': k}, 'fieldPaths': ['spec.rules.0.host']}]}
                        for k in (data if wire is None else wire)]
        (root / v.HOSTNAMES_COMPONENT).write_text(yaml.safe_dump(
            {'kind': 'Component', 'resources': ['hostnames.yaml'], 'replacements': replacements}))

    def test_hostnames_must_be_exact_dns_names(self):
        bad = ['https://www.example.com/', 'www.example.com:8443', 'bad_host.example.com',
               'www..example.com', 'www example.com', 'a' * 64 + '.example.com', 'localhost',
               v.PLACEHOLDER_HOST]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for value in bad:
                with self.subTest(value=value):
                    self.write_hostnames(root, {'web': repr(value)})
                    with self.assertRaises(v.Invalid):
                        v.load_hostnames(root)
            self.write_hostnames(root, {'web': 'www.example.com', 'mcp': 'www.example.com'})
            with self.assertRaisesRegex(v.Invalid, 'unique'):
                v.load_hostnames(root)
            self.write_hostnames(root, {'web': 'www.example.com', 'mcp': 'mcp.lan.example.invalid'})
            self.assertEqual(v.load_hostnames(root), {'web': 'www.example.com', 'mcp': 'mcp.lan.example.invalid'})

    def test_hostnames_component_wiring_is_validated(self):
        data = {'web': 'www.example.com', 'blog': 'blog.example.com'}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_hostnames(root, data, wire=['web'])
            with self.assertRaisesRegex(v.Invalid, 'exactly one replacement'):
                v.load_hostnames(root)
            self.write_hostnames(root, data, wire=['web', 'blog', 'blog'])
            with self.assertRaisesRegex(v.Invalid, 'exactly one replacement'):
                v.load_hostnames(root)
            self.write_hostnames(root, data)
            component = yaml.safe_load((root / v.HOSTNAMES_COMPONENT).read_text())
            component['replacements'][0]['targets'][0]['select']['name'] = 'website'
            (root / v.HOSTNAMES_COMPONENT).write_text(yaml.safe_dump(component))
            with self.assertRaisesRegex(v.Invalid, 'must target Ingress'):
                v.load_hostnames(root)
            self.write_hostnames(root, {'Web_Site': 'www.example.com'})
            with self.assertRaisesRegex(v.Invalid, 'DNS labels'):
                v.load_hostnames(root)

    @staticmethod
    def ingress(*hosts, tls=()):
        spec = {'rules': [{'host': h} for h in hosts]}
        if tls:
            spec['tls'] = [{'hosts': list(tls)}]
        return {'kind': 'Ingress', 'metadata': {'name': 'web'}, 'spec': spec}

    def test_source_routes_use_one_placeholder_rule(self):
        v.check_source_route(self.ingress(v.PLACEHOLDER_HOST))
        cases = [self.ingress(v.PLACEHOLDER_HOST, v.PLACEHOLDER_HOST),
                 self.ingress('www.example.com'),
                 self.ingress(v.PLACEHOLDER_HOST, tls=['www.example.com']),
                 {'kind': 'IngressRoute', 'spec': {'routes': [{'match': 'Host(`www.example.com`)'}]}}]
        for doc in cases:
            with self.subTest(doc=doc):
                with self.assertRaises(v.Invalid):
                    v.check_source_route(doc)

    def test_rendered_routes_belong_to_their_owner(self):
        hostnames = {'web': 'www.example.com', 'mcp': 'mcp.lan.example.com', 'draft': 'draft.example.invalid'}
        v.check_rendered_routes([self.ingress('www.example.com', tls=['www.example.com'])], hostnames, 'web')
        cases = [
            (self.ingress(v.PLACEHOLDER_HOST), 'web', 'placeholder'),
            (self.ingress('draft.example.invalid'), 'draft', 'undecided'),
            (self.ingress('mcp.lan.example.com'), 'web', 'not its own'),
            (self.ingress('www.example.com', tls=['other.example.com']), 'web', 'not its own'),
            (self.ingress('www.example.com'), 'traefik', 'no key'),
            (self.ingress('mcp.lan.example.com'), 'mcp', 'LAN-only'),
            ({'kind': 'Ingress', 'spec': {'rules': [{'http': {}}]}}, 'web', 'catch-all'),
            ({'kind': 'Ingress', 'spec': {'defaultBackend': {'service': {'name': 'web'}}}}, 'web', 'catch-all'),
            ({'kind': 'IngressRoute', 'spec': {'routes': [{'match': 'PathPrefix(`/`)'}]}}, 'web', 'not supported'),
            ({'kind': 'HTTPRoute', 'spec': {'hostnames': ['www.example.com']}}, 'web', 'not supported'),
            ({'kind': 'IngressRouteTCP', 'spec': {'routes': [{'match': 'HostSNI(`*`)'}]}}, 'mcp', 'not supported'),
        ]
        for doc, owner, message in cases:
            with self.subTest(owner=owner, message=message):
                with self.assertRaisesRegex(v.Invalid, message):
                    v.check_rendered_routes([doc], hostnames, owner)
        # Unregistered paths may be prepared before the domain is chosen.
        v.check_rendered_routes([self.ingress('draft.example.invalid')], hostnames, 'draft', registered=False)

    def test_service_owns_its_suffixed_hostname_keys(self):
        hostnames = {'status': 'status.example.com', 'status-ops': 'ops.example.com',
                     'statusx': 'x.example.com', 'web': 'www.example.com'}
        v.check_rendered_routes([self.ingress('status.example.com'), self.ingress('ops.example.com')],
                                hostnames, 'status')
        cases = [
            (self.ingress('x.example.com'), 'status'),  # a longer name without a dash is another service
            (self.ingress('www.example.com'), 'status'),
            (self.ingress('ops.example.com'), 'web'),
        ]
        for doc, owner in cases:
            with self.subTest(owner=owner, host=doc['spec']['rules'][0]['host']):
                with self.assertRaisesRegex(v.Invalid, 'not its own'):
                    v.check_rendered_routes([doc], hostnames, owner)

    def test_malformed_routes_raise_invalid_not_crash(self):
        for spec in ([], {'rules': ['x']}, {'rules': [{'host': v.PLACEHOLDER_HOST}], 'tls': ['host']}):
            with self.subTest(spec=spec):
                with self.assertRaises(v.Invalid):
                    v.check_source_route({'kind': 'Ingress', 'spec': spec})

    def test_source_routes_reject_other_kinds_and_catch_all(self):
        for doc in ({'kind': 'HTTPRoute', 'spec': {}}, {'kind': 'IngressRouteUDP', 'spec': {}},
                    {'kind': 'Ingress', 'spec': {'defaultBackend': {}, 'rules': [{'host': v.PLACEHOLDER_HOST}]}}):
            with self.subTest(kind=doc['kind']):
                with self.assertRaises(v.Invalid):
                    v.check_source_route(doc)

    @staticmethod
    def application(**source):
        base = {'repoURL': v.REPOSITORY_URL, 'targetRevision': 'main', 'path': 'apps/demo'}
        base.update(source)
        return {'metadata': {'name': 'demo'}, 'spec': {
            'source': {k: val for k, val in base.items() if val is not None},
            'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'},
            'syncPolicy': {'automated': {'selfHeal': True, 'prune': False}}}}

    def test_sources_must_render_like_argo_cd(self):
        v.check_application(self.application(), 'bootstrap/root-app.yaml')
        cases = {
            'foreign repository': self.application(repoURL='https://github.com/other/repo.git'),
            'kustomize options': self.application(kustomize={'namePrefix': 'x-'}),
            'plugin': self.application(plugin={'name': 'x'}),
            'directory outside root': self.application(directory={'recurse': True}),
            'recursive root': self.application(path='applications', directory={'recurse': True}),
            'other branch': self.application(targetRevision='dev'),
        }
        for name, app in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(v.Invalid):
                    v.check_application(app, 'bootstrap/root-app.yaml')

    def test_values_source_must_be_this_repository(self):
        chart = {'repoURL': 'https://charts.invalid', 'chart': 'demo', 'targetRevision': '1.2.3',
                 'helm': {'valueFiles': ['$values/platform/demo/values.yaml']}}
        app = self.application()
        app['spec'].pop('source')
        for values_url in ('https://github.com/other/repo.git', v.REPOSITORY_URL):
            app['spec']['sources'] = [chart, {'repoURL': values_url, 'targetRevision': 'main', 'ref': 'values'}]
            with self.subTest(values_url=values_url):
                if values_url == v.REPOSITORY_URL:
                    v.check_application(app, 'bootstrap/root-app.yaml')
                else:
                    with self.assertRaisesRegex(v.Invalid, 'REPOSITORY_URL'):
                        v.check_application(app, 'bootstrap/root-app.yaml')
        chart['helm']['parameters'] = [{'name': 'x', 'value': 'y'}]
        with self.assertRaisesRegex(v.Invalid, 'releaseName'):
            v.check_application(app, 'bootstrap/root-app.yaml')

    def test_automated_sync_cannot_be_disabled(self):
        app = self.application()
        app['spec']['syncPolicy']['automated']['enabled'] = False
        with self.assertRaisesRegex(v.Invalid, 'enabled'):
            v.check_application(app, 'bootstrap/root-app.yaml')

    def test_generators(self):
        with self.assertRaisesRegex(v.Invalid, 'secretGenerator'):
            v.check_kustomization({'secretGenerator': [{'name': 'x', 'literals': ['a=b']}]})
        with self.assertRaisesRegex(v.Invalid, 'IgnoreExtraneous'):
            v.check_kustomization({'configMapGenerator': [{'name': 'x'}]})
        v.check_kustomization({'configMapGenerator': [{'name': 'x'}], 'generatorOptions': {
            'annotations': {v.COMPARE_OPTIONS: 'IgnoreExtraneous'}}})

    def test_repository_url_normalization(self):
        same = ['https://github.com/Charlene-HSU/gitops-kubernetes-platform.git',
                'https://github.com/charlene-hsu/gitops-kubernetes-platform/',
                'git@github.com:Charlene-HSU/gitops-kubernetes-platform.git']
        self.assertEqual(len({v.normalize_repository(u) for u in same}), 1)
        self.assertNotEqual(v.normalize_repository('https://github.com/wowkfccc/gitops-kubernetes-platform.git'),
                            v.normalize_repository(v.REPOSITORY_URL))

    def test_malformed_file_is_reported_per_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.35.9+k3s1\n')
            (root / 'a.yaml').write_text('kind: Ingress\nspec:\n  rules: [x]\n')
            (root / 'b.yaml').write_text('kind: Secret\nstringData:\n  k: v\n')
            with patch.object(v, 'repository_files', return_value=['a.yaml', 'b.yaml']):
                failures = v.structural(root)[0]
            self.assertEqual([f.split(':')[0] for f in failures], ['a.yaml', 'b.yaml'])

    def test_lan_only_service_cannot_get_a_route(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.35.9+k3s1\n')
            (root / 'apps/mcp').mkdir(parents=True)
            (root / 'apps/mcp/ingress.yaml').write_text(
                f'apiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata:\n  name: mcp\n'
                f'spec:\n  rules:\n    - host: {v.PLACEHOLDER_HOST}\n')
            with patch.object(v, 'repository_files', return_value=['apps/mcp/ingress.yaml']):
                failures = v.structural(root)[0]
            self.assertEqual(len(failures), 1)
            self.assertIn('LAN-only', failures[0])

    def test_wrong_git_remote_fails_structural_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.35.9+k3s1\n')
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'remote', 'add', 'origin',
                            'https://github.com/wowkfccc/gitops-kubernetes-platform.git'], cwd=root, check=True)
            with patch.object(v, 'repository_files', return_value=[]):
                failures = v.structural(root)[0]
            self.assertEqual(len(failures), 1)
            self.assertIn('git remote', failures[0])
            subprocess.run(['git', 'remote', 'set-url', 'origin', v.REPOSITORY_URL], cwd=root, check=True)
            with patch.object(v, 'repository_files', return_value=[]):
                self.assertEqual(v.structural(root)[0], [])

    def test_unexpected_structure_error_is_reported_per_file(self):
        """A shape the explicit checks do not anticipate still yields a per-file error."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.35.9+k3s1\n')
            (root / 'applications').mkdir()
            (root / 'applications/app-demo.yaml').write_text(
                'kind: Application\nmetadata:\n  name: demo\n  finalizers: [resources-finalizer.argocd.argoproj.io]\n'
                '  annotations: [not-a-mapping]\nspec:\n  source: {repoURL: ' + v.REPOSITORY_URL + ', '
                'targetRevision: main, path: apps/demo}\n  destination: {server: https://kubernetes.default.svc, '
                'namespace: demo}\n  syncPolicy: {automated: {selfHeal: true, prune: false}}\n')
            (root / 'b.yaml').write_text('kind: Secret\nstringData:\n  k: v\n')
            with patch.object(v, 'repository_files', return_value=['applications/app-demo.yaml', 'b.yaml']):
                failures = v.structural(root)[0]
            self.assertEqual(len(failures), 2)
            self.assertIn('malformed resource structure (AttributeError)', failures[0])

if __name__ == '__main__':
    unittest.main()
