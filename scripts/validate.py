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


def check_resources(documents):
    for doc in documents:
        for item in walk(doc):
            if item.get('kind') == 'Secret' and (item.get('data') or item.get('stringData')):
                raise Invalid('Secret data is forbidden; commit SealedSecrets instead')
            if 'imagePullSecrets' in item:
                raise Invalid('use host registries.yaml instead of imagePullSecrets')
            if 'image' in item and isinstance(item['image'], str) and not image_pinned(item['image']):
                raise Invalid('container image requires a digest or non-floating explicit tag')
            if item.get('helmCharts'):
                raise Invalid('Kustomize helmCharts is not supported; use a multi-source Application')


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
        if not source.get('repoURL') or not source.get('targetRevision'):
            raise Invalid('every Application source needs repoURL and targetRevision')
        if source.get('chart'):
            if not EXACT_VERSION.fullmatch(str(source['targetRevision'])):
                raise Invalid('Helm chart revision must be an exact version')
            if not any(s.get('ref') == 'values' for s in sources):
                raise Invalid('chart must use a Git values source with ref: values')
        elif source['targetRevision'] != 'main':
            raise Invalid('project Git sources must track main')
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
            docs = load_yaml(text)
            if relative.endswith('.example'):
                continue  # Templates need valid YAML, but are intentionally not deployable.
            if PLACEHOLDER.search(text):
                raise Invalid('unresolved placeholder in active YAML')
            check_resources(docs)
            for doc in docs:
                if not isinstance(doc, dict):
                    raise Invalid('active YAML document must be a mapping')
                if doc.get('kind') == 'Application':
                    if relative.startswith(('apps/', 'platform/')):
                        raise Invalid('Application belongs in applications/, not a child source')
                    check_application(doc, relative)
                    applications.append((relative, doc))
        except (Invalid, UnicodeError) as exc:
            failures.append(f'{relative}: {exc}')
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
                if path == root / 'applications':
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
            check_resources(load_yaml(output))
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
            check_resources(load_yaml(output))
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
    except (Invalid, OSError, subprocess.CalledProcessError, KeyError, TypeError) as exc:
        print(f'ERROR: validation could not complete ({type(exc).__name__}): {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
