"""Regression checks for failures that could otherwise falsely approve a deploy."""
import importlib.util
import tempfile
import unittest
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
                v.render(Path('.'), [], '1.34.12')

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
                'source': {'repoURL': 'https://git.invalid/platform.git', 'targetRevision': 'main', 'path': 'x'},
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
            'source': {'repoURL': 'https://git.invalid/platform.git', 'targetRevision': 'main', 'path': 'apps/demo'},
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
                        {'repoURL': 'https://git.invalid/platform.git', 'targetRevision': 'main', 'ref': 'values'}],
            'destination': {'server': 'https://kubernetes.default.svc', 'namespace': 'demo'},
            'syncPolicy': {'automated': {'selfHeal': True, 'prune': False}}}}
        with self.assertRaisesRegex(v.Invalid, 'exact version'):
            v.check_application(app, 'bootstrap/root-app.yaml')

    def test_templates_parse_but_active_placeholders_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bootstrap/k3s').mkdir(parents=True)
            (root / 'bootstrap/k3s/VERSION').write_text('v1.34.12+k3s1\n')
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


if __name__ == '__main__':
    unittest.main()
