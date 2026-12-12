"""Portable input boundary: tiny v4 fixtures, no Java/model/runtime launch."""
import copy
import json
import unittest

from prepare_bundle_test import PrepareBundleTest
from owned_inputs import input_digest, read_input_index


class PortablePrepareTest(PrepareBundleTest):
    def test_normal_prepare_portable_digest_matches_existing_algorithm(self):
        value = self.prepare_success()
        self.assertEqual(input_digest(value), value['inputDigest'])
        # Internal hashing is deliberately unchanged, including floats.
        self.assertIsInstance(self.ai.digest({'internal': 1.0}), str)

    def test_malformed_verified_source_facts_fail_before_input_publication(self):
        f = self.fixture
        original = copy.deepcopy(f.facts_value)
        for key, value in [('apiSha256', 1.0), ('apiSha256', None), ('apiSha256', 'bad'),
                           ('declaredNames', [1e-7]), ('declaredNames', [2 ** 53]),
                           ('declaredNames', 'name'), ('usedNames', [True]),
                           ('usedNames', [None]), ('types', [1])]:
            with self.subTest(key=key, value=value):
                f.facts_value = copy.deepcopy(original)
                f.facts_value[self.java_name][key] = value
                f.facts.write_text(json.dumps({'files': f.facts_value}))
                f.seal()  # Valid byte attestation is not a semantic type check.
                with self.assertRaisesRegex(ValueError, 'Invalid model source facts'):
                    self.ai.prepare(self.args)
                self.assertFalse(self.target.exists())
                self.assert_no_launch()

    def test_missing_optional_source_fact_fields_stay_absent(self):
        f = self.fixture
        for key in ('apiSha256', 'declaredNames', 'usedNames'):
            del f.facts_value[self.java_name][key]
        f.facts.write_text(json.dumps({'files': f.facts_value}))
        f.seal()
        value = self.prepare_success()
        self.assertEqual(value['sourceAudit']['types']['Owned'], {'file': self.java_name})

    def test_prepare_rejects_nonportable_numbers_before_publication(self):
        from unittest.mock import patch
        for number in (1.0, 1e-7, 2 ** 53):
            with self.subTest(number=number), patch.object(self.ai, 'binding_evidence', return_value={'number': number}):
                with self.assertRaisesRegex(ValueError, 'Nonportable model input'):
                    self.ai.prepare(self.args)
                self.assertFalse(self.target.exists())
                self.assert_no_launch()

    def test_historical_input_rejects_float_and_unsafe_integer_even_with_valid_digest(self):
        value = self.prepare_success()
        for number in (1.0, 1e-7, 2 ** 53, -(2 ** 53)):
            bad = copy.deepcopy(value)
            bad['modelInput']['extra'] = {'n': number}
            bad['inputDigest'] = self.ai.digest({k: v for k, v in bad.items() if k != 'inputDigest'})
            with self.assertRaisesRegex(ValueError, 'Nonportable model input'):
                read_input_index(bad, directory=self.fixture.directory,
                                 cache_root=self.fixture.cache, source_commit=self.fixture.commit)
            self.assert_no_launch()


if __name__ == '__main__':
    unittest.main()
