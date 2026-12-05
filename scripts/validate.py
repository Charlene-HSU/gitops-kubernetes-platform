#!/usr/bin/env python3
"""Read-only repository checks and optional rendering; never contacts a cluster."""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

try:
    import yaml
except ImportError:
    sys.exit('ERROR: PyYAML is required; see bootstrap/README.md (no automatic installation).')

ROOT = Path(__file__).resolve().parents[1]
CRD_SCHEMA = ('https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/'
              '{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json')
EXACT_VERSION = re.compile(r'^v?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$')
PLACEHOLDER = re.compile(r'REPLACE_[A-Z_]+')
HOSTNAMES = 'components/hostnames/hostnames.yaml'
PLACEHOLDER_HOST = 'hostname.set-by-components-hostnames.invalid'
DNS_NAME = re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?')
HOSTNAMES_COMPONENT = 'components/hostnames/kustomization.yaml'
HOST_FIELDS = {'spec.rules.0.host', 'spec.tls.0.hosts.0'}
DNS_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
# The one repository every project Git source must point at. Keep in sync with `git remote`.
REPOSITORY_URL = 'https://github.com/Charlene-HSU/gitops-kubernetes-platform.git'
# Services whose LAN-only access has no enforcement mechanism yet: no HTTP route allowed.
LAN_ONLY_UNENFORCED = {'mcp'}
# Every routing API that could expose a Service. Only Ingress is supported, because only
# Ingress hosts can be filled from components/hostnames; the rest are rejected outright.
ROUTE_KINDS = {'Ingress', 'IngressRoute', 'IngressRouteTCP', 'IngressRouteUDP',
               'HTTPRoute', 'GRPCRoute', 'TLSRoute', 'TCPRoute', 'UDPRoute'}
# Application source fields the local renderer reproduces faithfully. Anything else
# (kustomize, plugin, extra helm options, ...) would render differently from Argo CD.
SOURCE_KEYS = {
    'chart': {'repoURL', 'chart', 'targetRevision', 'helm'},
    'ref': {'repoURL', 'targetRevision', 'ref'},
    'path': {'repoURL', 'targetRevision', 'path'},
}
HELM_KEYS = {'releaseName', 'valueFiles'}
ROOT_DIRECTORY = {'recurse': False, 'include': '*.yaml'}
COMPARE_OPTIONS = 'argocd.argoproj.io/compare-options'
PSA_ENFORCE = 'pod-security.kubernetes.io/enforce'
# Pod settings that break out of the container onto the single host. Rejected for services.
HOST_ESCAPE_FLAGS = ('privileged', 'allowPrivilegeEscalation', 'hostPID', 'hostNetwork', 'hostIPC')


class Invalid(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise Invalid('duplicate YAML key')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def load_yaml(text):
    try:
        return [item for item in yaml.load_all(text, Loader=UniqueLoader) if item is not None]
    except (yaml.YAMLError, TypeError, ValueError) as exc:
        # Parser exceptions may contain secret-bearing snippets; never echo them.
        raise Invalid('invalid YAML or duplicate mapping key') from exc


def local_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise Invalid('path escapes repository')
    return path


def image_pinned(image):
    if '@sha256:' in image:
        return bool(re.fullmatch(r'.+@sha256:[a-fA-F0-9]{64}', image))
    tag = image.rsplit('/', 1)[-1].partition(':')[2]
    # Immutability of a non-floating tag still needs registry-side enforcement.
    return bool(tag) and tag.lower() not in {'latest', 'stable', 'main', 'master', 'dev', 'edge'}


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def expand_lists(documents):
    """Flatten Kubernetes `*List` collections, as Argo CD and kubeconform do, so every
    check sees each resource individually instead of only the wrapper."""
    for doc in documents:
        if isinstance(doc, dict) and str(doc.get('kind', '')).endswith('List') and 'items' in doc:
            yield from expand_lists(sequence(doc.get('items'), f'{doc.get("kind")} items'))
        else:
            yield doc


def check_pod_security(documents):
    """Services must not escape to the host: the cluster is one node, so a privileged Pod is root on it."""
    for doc in documents:
        for item in walk(doc):
            for flag in HOST_ESCAPE_FLAGS:
                if item.get(flag) is True:
                    raise Invalid(f'{flag}: true is forbidden for services (Pod Security restricted)')
            if 'hostPath' in item:
                raise Invalid('hostPath volumes are forbidden for services')
            if 'hostPort' in item:
                raise Invalid('hostPort is forbidden for services; route through Traefik')
            capabilities = item.get('capabilities')
            if isinstance(capabilities, dict) and capabilities.get('add'):
                raise Invalid('adding Linux capabilities is forbidden for services')
            if item.get('kind') == 'Namespace':
                labels = (item.get('metadata') or {}).get('labels') or {}
                if labels.get(PSA_ENFORCE) != 'restricted':
                    raise Invalid(f'service Namespace needs label {PSA_ENFORCE}: restricted')


def check_resources(documents):
    for doc in documents:
        # A CRD's openAPIV3Schema describes fields such as imagePullSecrets and image;
        # it does not set them, so only object-level rules apply to it.
        schema_only = isinstance(doc, dict) and doc.get('kind') == 'CustomResourceDefinition'
        for item in walk(doc):
            if item.get('kind') == 'Secret' and (item.get('data') or item.get('stringData')):
                raise Invalid('Secret data is forbidden; commit SealedSecrets instead')
            if schema_only:
                continue
            if 'imagePullSecrets' in item:
                raise Invalid('use host registries.yaml instead of imagePullSecrets')
            if 'image' in item and isinstance(item['image'], str) and not image_pinned(item['image']):
                raise Invalid('container image requires a digest or non-floating explicit tag')
            if item.get('helmCharts'):
                raise Invalid('Kustomize helmCharts is not supported; use a multi-source Application')


def mapping(value, what):
    if not isinstance(value, dict):
        raise Invalid(f'{what} must be a mapping')
    return value


def sequence(value, what):
    if value is None:
        return []
    if not isinstance(value, list):
        raise Invalid(f'{what} must be a list')
    return value


def normalize_repository(url):
    url = url.strip().rstrip('/')
    match = re.fullmatch(r'(?:ssh://)?git@([^:/]+)[:/](.+)', url)
    if match:
        url = f'https://{match.group(1)}/{match.group(2)}'
    return url.removesuffix('.git').lower()


def check_remote(root):
    """The configured origin, if any, must be the repository Applications point at."""
    proc = subprocess.run(['git', 'remote', 'get-url', 'origin'], cwd=root, capture_output=True, text=True)
    if proc.returncode == 0 and normalize_repository(proc.stdout) != normalize_repository(REPOSITORY_URL):
        raise Invalid('git origin differs from REPOSITORY_URL; Applications would track another repository')


def load_hostnames(root):
    """Return {service key: hostname}, validating values and the component wiring."""
    docs = load_yaml((root / HOSTNAMES).read_text())
    if len(docs) != 1:
        raise Invalid('hostnames.yaml must contain exactly one document')
    config = mapping(docs[0], 'hostnames.yaml')
    metadata = mapping(config.get('metadata'), 'hostnames metadata')
    annotations = mapping(metadata.get('annotations') or {}, 'hostnames annotations')
    if config.get('kind') != 'ConfigMap' or metadata.get('name') != 'hostnames' \
            or annotations.get('config.kubernetes.io/local-config') != 'true':
        raise Invalid('hostnames.yaml must be the local-config ConfigMap named hostnames')
    data = mapping(config.get('data'), 'hostnames data')
    if not data:
        raise Invalid('hostnames.yaml needs at least one hostname')
    for key, value in data.items():
        if not isinstance(key, str) or not DNS_LABEL.fullmatch(key):
            raise Invalid('hostname keys must be service names (DNS labels)')
        if not isinstance(value, str) or not DNS_NAME.fullmatch(value) or value == PLACEHOLDER_HOST:
            raise Invalid(f'hostname for key {key!r} is not a valid DNS name')
    if len(set(data.values())) != len(data):
        raise Invalid('hostnames must be unique')
    component = mapping(yaml.safe_load((root / HOSTNAMES_COMPONENT).read_text()), 'hostnames component')
    if component.get('kind') != 'Component' or 'hostnames.yaml' not in sequence(component.get('resources'), 'resources'):
        raise Invalid('components/hostnames must be a Component that includes hostnames.yaml')
    wired = []
    for replacement in sequence(component.get('replacements'), 'replacements'):
        source = mapping(mapping(replacement, 'replacement').get('source'), 'replacement source')
        key = str(source.get('fieldPath', '')).removeprefix('data.')
        if source.get('kind') != 'ConfigMap' or source.get('name') != 'hostnames' or key not in data:
            raise Invalid('each replacement must read data.<key> of the hostnames ConfigMap')
        targets = sequence(replacement.get('targets'), 'replacement targets')
        if len(targets) != 1:
            raise Invalid(f'replacement for {key!r} must have exactly one target')
        target = mapping(targets[0], 'replacement target')
        fields = set(sequence(target.get('fieldPaths'), 'fieldPaths'))
        if target.get('select') != {'kind': 'Ingress', 'name': key} \
                or 'spec.rules.0.host' not in fields or not fields <= HOST_FIELDS:
            raise Invalid(f'replacement for {key!r} must target Ingress {key!r} at spec.rules.0.host')
        wired.append(key)
    if sorted(wired) != sorted(data):
        raise Invalid('every hostnames key needs exactly one replacement')
    return dict(data)


def ingress_hosts(doc):
    """Hosts an Ingress routes; None marks a catch-all (rule without host, or defaultBackend)."""
    spec = mapping(doc.get('spec'), 'Ingress spec')
    hosts = [None] if spec.get('defaultBackend') is not None else []
    for rule in sequence(spec.get('rules'), 'Ingress rules'):
        hosts.append(mapping(rule, 'Ingress rule').get('host'))
    for tls in sequence(spec.get('tls'), 'Ingress tls'):
        for host in sequence(mapping(tls, 'Ingress tls entry').get('hosts'), 'tls hosts'):
            hosts.append(host)
    return hosts


def check_route_kind(doc):
    if doc.get('kind') != 'Ingress':
        raise Invalid(f'{doc.get("kind")} is not supported; expose HTTP only through an Ingress whose host '
                      'comes from components/hostnames (disable routes bundled in Helm charts)')


def check_source_route(doc):
    """Before rendering: one Ingress rule with the placeholder; components/hostnames fills it in."""
    check_route_kind(doc)
    spec = mapping(doc.get('spec'), 'Ingress spec')
    if spec.get('defaultBackend') is not None:
        raise Invalid('Ingress defaultBackend is a catch-all route; use one host rule')
    if len(sequence(spec.get('rules'), 'Ingress rules')) != 1:
        raise Invalid('Ingress must have exactly one rule; components/hostnames fills rules[0] only')
    if any(host != PLACEHOLDER_HOST for host in ingress_hosts(doc)):
        raise Invalid(f'Ingress hosts must be {PLACEHOLDER_HOST}; set real names in {HOSTNAMES}')


def owned_hostnames(hostnames, owner):
    """Hostnames `owner` may route: its own key plus keys named `<owner>-<suffix>`."""
    return {host for key, host in hostnames.items() if key == owner or key.startswith(f'{owner}-')}


def check_rendered_routes(docs, hostnames, owner, registered=True):
    """After rendering: routes of `owner` (the service/Application) may only use its own hostnames.

    A service owns the hostnames key equal to its name and any `<name>-<suffix>` keys,
    so one Application can serve several hosts (status and status-ops, for example).
    A registered (deployable) source must not use an undecided .invalid name; an
    unregistered path being prepared may, so manifests can be written before the domain.
    """
    for doc in expand_lists(docs):
        if not isinstance(doc, dict) or doc.get('kind') not in ROUTE_KINDS:
            continue
        check_route_kind(doc)
        if owner in LAN_ONLY_UNENFORCED:
            raise Invalid(f'{owner} is LAN-only and its enforcement is undecided; it must not render any route')
        expected = owned_hostnames(hostnames, owner)
        for host in ingress_hosts(doc):
            if host is None:
                raise Invalid('Ingress has a catch-all rule or defaultBackend without a host')
            if host == PLACEHOLDER_HOST:
                raise Invalid('Ingress kept the placeholder host; include components/hostnames '
                              'and name the Ingress after its hostnames key')
            if not expected:
                raise Invalid(f'{owner} has no key in {HOSTNAMES}, so it may not render routes')
            if host not in expected:
                raise Invalid(f'{owner} routes a host that is not its own {HOSTNAMES} entry')
            if registered and host.endswith('.invalid'):
                raise Invalid('Ingress uses an undecided .invalid hostname; choose the domain first')


def check_kustomization(doc):
    """Generators: no Secrets in Git; generated ConfigMaps must not block sync with prune disabled."""
    if doc.get('secretGenerator'):
        raise Invalid('secretGenerator puts Secret data in Git; use SealedSecrets')
    if doc.get('configMapGenerator'):
        options = mapping(doc.get('generatorOptions') or {}, 'generatorOptions')
        annotations = mapping(options.get('annotations') or {}, 'generatorOptions.annotations')
        if 'IgnoreExtraneous' not in str(annotations.get(COMPARE_OPTIONS, '')):
            raise Invalid(f'configMapGenerator needs generatorOptions.annotations {COMPARE_OPTIONS}: '
                          'IgnoreExtraneous; old hashed ConfigMaps are never pruned')


def check_source(source, sources):
    if source.get('chart'):
        kind = 'chart'
    elif source.get('ref'):
        kind = 'ref'
    elif source.get('path'):
        kind = 'path'
    else:
        raise Invalid('Application source needs chart, ref or path')
    allowed = set(SOURCE_KEYS[kind])
    if kind == 'path' and source['path'] == 'applications':
        allowed.add('directory')
        if source.get('directory', ROOT_DIRECTORY) != ROOT_DIRECTORY:
            raise Invalid('the applications/ directory source must be non-recursive *.yaml')
    extra = set(source) - allowed
    if extra:
        raise Invalid(f'unsupported source fields {sorted(extra)}; the local renderer would differ from Argo CD')
    if not source.get('repoURL') or not source.get('targetRevision'):
        raise Invalid('every Application source needs repoURL and targetRevision')
    if kind == 'chart':
        if not EXACT_VERSION.fullmatch(str(source['targetRevision'])):
            raise Invalid('Helm chart revision must be an exact version')
        helm = mapping(source.get('helm') or {}, 'helm')
        if set(helm) - HELM_KEYS:
            raise Invalid('only helm.releaseName and helm.valueFiles are supported')
        values = sequence(helm.get('valueFiles'), 'valueFiles')
        if not values or not all(isinstance(v, str) and v.startswith('$values/') for v in values):
            raise Invalid('chart valueFiles must use $values/ from this repository')
        if not any(s.get('ref') == 'values' for s in sources):
            raise Invalid('chart must use a Git values source with ref: values')
        return
    if source['repoURL'] != REPOSITORY_URL:
        raise Invalid('project Git sources must use REPOSITORY_URL; another repository would not render locally')
    if source['targetRevision'] != 'main':
        raise Invalid('project Git sources must track main')


def check_application(doc, relative):
    spec = doc.get('spec', {})
    metadata = doc.get('metadata', {})
    if not isinstance(spec, dict) or not isinstance(metadata, dict):
        raise Invalid('Application spec and metadata must be mappings')
    name = metadata.get('name', '')
    if not isinstance(name, str) or len(name) > 63 or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?', name):
        raise Invalid('Application name must be a DNS label of at most 63 characters')
    destination = spec.get('destination', {})
    if not isinstance(destination, dict) or destination.get('server') != 'https://kubernetes.default.svc' or not destination.get('namespace'):
        raise Invalid('Application requires the in-cluster destination and an explicit namespace')
    if 'source' in spec and 'sources' in spec:
        raise Invalid('Application cannot declare both source and sources')
    sources = spec.get('sources') or [spec.get('source', {})]
    if not isinstance(sources, list) or not all(isinstance(source, dict) for source in sources):
        raise Invalid('Application sources must be mappings')
    sync_policy = spec.get('syncPolicy') or {}
    if not isinstance(sync_policy, dict):
        raise Invalid('Application syncPolicy must be a mapping')
    if 'CreateNamespace=true' in (sync_policy.get('syncOptions') or []):
        raise Invalid('namespaces are created by namespace.yaml manifests, not CreateNamespace=true')
    # Decided policy: automated sync with selfHeal; prune stays disabled.
    automated = sync_policy.get('automated')
    if not isinstance(automated, dict) or automated.get('selfHeal') is not True:
        raise Invalid('Application requires syncPolicy.automated.selfHeal: true')
    if automated.get('enabled', True) is not True:
        raise Invalid('Application must not set syncPolicy.automated.enabled: false')
    if automated.get('prune') is not False:
        raise Invalid('Application requires syncPolicy.automated.prune: false')
    child = relative.startswith('applications/')
    if child:
        metadata = doc.get('metadata', {})
        if 'resources-finalizer.argocd.argoproj.io' not in metadata.get('finalizers', []):
            raise Invalid('child Application requires resources finalizer')
        expected = '1' if Path(relative).name.startswith('app-') else None
        wave = metadata.get('annotations', {}).get('argocd.argoproj.io/sync-wave')
        if str(wave) not in ({expected} if expected else {'-1', '0'}):
            raise Invalid('child Application has missing or incorrect sync wave')
        if Path(relative).stem not in {f'app-{name}', f'platform-{name}'}:
            raise Invalid('Application filename must match its component name')
    for source in sources:
        check_source(source, sources)
    return sources


def repository_files(root):
    proc = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                          cwd=root, capture_output=True, check=True)
    return sorted(set(proc.stdout.decode().strip('\0').split('\0')) - {''})


def check_links(root, relative, text):
    # Inline Markdown links only. External URLs and reference-style links are not fetched.
    for target in re.findall(r'(?<!!)\[[^\]]*\]\(([^\s)]+)\)', text):
        if urlsplit(target).scheme or target.startswith('#'):
            continue
        path = unquote(target.split('#', 1)[0])
        if path and not local_path(root, str(Path(relative).parent / path)).exists():
            raise Invalid('broken local Markdown link')


def structural(root):
    failures = []
    applications = []
    for relative in repository_files(root):
        path = local_path(root, relative)
        if not path.is_file():
            continue
        try:
            if path.suffix == '.md':
                check_links(root, relative, path.read_text())
            is_yaml = path.suffix in {'.yaml', '.yml'} or relative.endswith(('.yaml.example', '.yml.example'))
            if relative == '.yamllint':
                is_yaml = True
            if not is_yaml:
                continue
            text = path.read_text()
            docs = list(expand_lists(load_yaml(text)))
            if relative.endswith('.example'):
                continue  # Templates need valid YAML, but are intentionally not deployable.
            if PLACEHOLDER.search(text):
                raise Invalid('unresolved placeholder in active YAML')
            if relative == HOSTNAMES:
                load_hostnames(root)
            check_resources(docs)
            if relative.startswith('apps/'):
                check_pod_security(docs)
            for doc in docs:
                if not isinstance(doc, dict):
                    raise Invalid('active YAML document must be a mapping')
                if Path(relative).name == 'kustomization.yaml':
                    check_kustomization(doc)
                if doc.get('kind') in ROUTE_KINDS:
                    service = Path(relative).parts[1] if relative.startswith('apps/') else None
                    if service in LAN_ONLY_UNENFORCED:
                        raise Invalid(f'{service} is LAN-only and its enforcement is undecided; no HTTP route yet')
                    check_source_route(doc)
                if doc.get('kind') == 'Application':
                    if relative.startswith(('apps/', 'platform/')):
                        raise Invalid('Application belongs in applications/, not a child source')
                    check_application(doc, relative)
                    applications.append((relative, doc))
        except (Invalid, UnicodeError) as exc:
            failures.append(f'{relative}: {exc}')
        except (AttributeError, KeyError, TypeError) as exc:
            # Malformed structure; report per file and keep checking the rest.
            failures.append(f'{relative}: malformed resource structure ({type(exc).__name__})')
    try:
        check_remote(root)
    except Invalid as exc:
        failures.append(f'git remote: {exc}')
    version = (root / 'bootstrap/k3s/VERSION').read_text().strip()
    if not re.fullmatch(r'v\d+\.\d+\.\d+\+k3s\d+', version):
        failures.append('bootstrap/k3s/VERSION: exact K3s release required')
    return failures, applications, version.removeprefix('v').split('+', 1)[0]


def command(args, root, stdin=None):
    try:
        result = subprocess.run(args, cwd=root, input=stdin, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise Invalid(f'missing tool: {args[0]}') from exc
    if result.returncode:
        # Chart renderers and validators may print Secret bodies. Keep output private.
        raise Invalid(f'{args[0]} failed (exit {result.returncode}); inspect locally without exposing secrets')
    return result.stdout


def chart_command(root, app, source):
    spec = app['spec']
    refs = {s.get('ref'): s for s in spec.get('sources', []) if s.get('ref')}
    helm = source.get('helm', {})
    unsupported = set(helm) - {'releaseName', 'valueFiles'}
    if unsupported:
        raise Invalid('renderer supports releaseName/valueFiles only; extend it before using other Helm options')
    chart = source['chart']
    if source['repoURL'].startswith('oci://'):
        chart = source['repoURL'].rstrip('/') + '/' + chart
        args = ['helm', 'template', helm.get('releaseName', app['metadata']['name']), chart]
    else:
        args = ['helm', 'template', helm.get('releaseName', app['metadata']['name']), chart,
                '--repo', source['repoURL']]
    args += ['--version', str(source['targetRevision']), '--namespace', spec['destination']['namespace'],
             '--include-crds']
    values = helm.get('valueFiles', [])
    if not values:
        raise Invalid('chart requires committed valueFiles')
    for value in values:
        if not value.startswith('$values/') or 'values' not in refs:
            raise Invalid('valueFiles must use $values/ from this repository')
        path = local_path(root, value[len('$values/'):])
        if not path.is_file():
            raise Invalid('referenced Helm values file is missing')
        args += ['--values', str(path)]
    return args


def render(root, applications, version):
    if not shutil.which('yamllint'):
        raise Invalid('missing tool: yamllint (full validation cannot pass)')
    command(['yamllint', '.'], root)
    schema_args = ['kubeconform', '-strict', '-summary', '-kubernetes-version', version,
                   '-schema-location', 'default', '-schema-location', CRD_SCHEMA]
    schema_dir = root / 'schemas'
    if schema_dir.exists():
        schema_args += ['-schema-location', str(schema_dir / '{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json')]
    hostnames = load_hostnames(root)
    rendered_paths = set()
    count = 0
    for relative, app in applications:
        # Also validate Application resources themselves against their CRD schema.
        command(schema_args, root, yaml.safe_dump(app))
        count += 1
        sources = app['spec'].get('sources') or [app['spec']['source']]
        for source in sources:
            if source.get('chart'):
                args = chart_command(root, app, source) + ['--kube-version', version]
                output = command(args, root)
            elif source.get('path'):
                path = local_path(root, source['path'])
                if source['path'] in rendered_paths:
                    continue
                rendered_paths.add(source['path'])
                if source['path'] == 'applications':
                    # Same plain-directory source as root; never feed README to kubectl.
                    docs = []
                    for file in sorted(path.glob('*.yaml')):
                        docs.extend(load_yaml(file.read_text()))
                    output = yaml.safe_dump_all(docs)
                else:
                    if not (path / 'kustomization.yaml').is_file():
                        raise Invalid('Git manifest source needs kustomization.yaml for this renderer')
                    output = command(['kubectl', 'kustomize', str(path)], root)
            else:
                continue  # ref-only values source is not an additional manifest source.
            rendered = list(expand_lists(load_yaml(output)))
            check_resources(rendered)
            if Path(relative).name.startswith('app-'):
                check_pod_security(rendered)
            check_rendered_routes(rendered, hostnames, app['metadata']['name'])
            command(schema_args, root, output)
            count += 1
        print(f'PASS render and schema: {relative}')
    # Validate unregistered Kustomize paths too, so changed service paths are covered.
    for parent in ('apps', 'platform', 'bootstrap'):
        for kustomization in sorted((root / parent).rglob('kustomization.yaml')):
            path = kustomization.parent
            if str(path.relative_to(root)) in rendered_paths:
                continue
            output = command(['kubectl', 'kustomize', str(path)], root)
            rendered = list(expand_lists(load_yaml(output)))
            check_resources(rendered)
            parts = path.relative_to(root).parts
            if parts[0] == 'apps':
                check_pod_security(rendered)
            owner = parts[1] if len(parts) > 1 and parts[0] in ('apps', 'platform') else parts[0]
            check_rendered_routes(rendered, hostnames, owner, registered=False)
            command(schema_args, root, output)
            count += 1
    if not count:
        print('SKIP render/schema: no active Applications or Kustomize paths; values/templates are not deployments')
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render', action='store_true', help='require yamllint, render active sources, run kubeconform')
    args = parser.parse_args()
    try:
        failures, applications, version = structural(ROOT)
        if failures:
            for failure in failures:
                print('ERROR:', failure, file=sys.stderr)
            return 1
        print(f'PASS structural checks; {len(applications)} active Applications; Kubernetes {version}')
        if args.render:
            render(ROOT, applications, version)
        else:
            print('NOT RUN: yamllint, rendering, schema validation, cluster checks (use --render for offline deployment checks)')
    except (Invalid, OSError, subprocess.CalledProcessError, KeyError, TypeError, AttributeError) as exc:
        print(f'ERROR: validation could not complete ({type(exc).__name__}): {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
