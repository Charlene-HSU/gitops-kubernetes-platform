import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('generate_crd_schema', ROOT / 'scripts/generate_crd_schema.py')
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class Inline(unittest.TestCase):
    DEFINITIONS = {
        'Root': {'properties': {'schema': {'$ref': '#/definitions/Props'}}},
        'Props': {'properties': {
            'items': {'$ref': '#/definitions/Props'},
            '$ref': {'type': 'string'},
        }},
    }

    def test_recursion_is_cut_and_objects_are_closed(self):
        schema = g.inline(self.DEFINITIONS['Root'], self.DEFINITIONS, frozenset({'Root'}))
        props = schema['properties']['schema']
        self.assertIs(schema['additionalProperties'], False)
        self.assertIs(props['additionalProperties'], False)
        self.assertEqual(props['properties']['items'], {})

    def test_property_named_ref_is_not_followed(self):
        schema = g.inline(self.DEFINITIONS['Props'], self.DEFINITIONS, frozenset({'Props'}))
        self.assertEqual(schema['properties']['$ref'], {'type': 'string'})

    def test_committed_schema_matches_pinned_kubernetes_version(self):
        path = ROOT / 'schemas/apiextensions.k8s.io/customresourcedefinition_v1.json'
        version = (ROOT / 'bootstrap/k3s/VERSION').read_text().strip().removeprefix('v').split('+')[0]
        self.assertIn(f'/v{version}/_definitions.json', path.read_text())


if __name__ == '__main__':
    unittest.main()
