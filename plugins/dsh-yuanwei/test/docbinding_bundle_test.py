"""Exact docbinding consumes trusted v4 facts; no Java/models or source hashing."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_v02_e2e_test as fixture
import ai_bridge as ai


class DocbindingBundleTests(unittest.TestCase):
    setUp = fixture.DraftV02EndToEndTests.setUp
    git = fixture.DraftV02EndToEndTests.git
    write = fixture.DraftV02EndToEndTests.write
    producer = fixture.DraftV02EndToEndTests.producer

    def trusted(self):
        return dict(trusted_repo=self.repo, trusted_commit=self.commit,
                    cache_root=self.cache, index_path=self.index_path)

    def fingerprints(self):
        return ai.fingerprints(ai.binding_module(), self.index, self.snapshot,
                               self.directory, **self.trusted())

    def test_exact_canonical_method_and_entry_semantics_without_extra_java(self):
        binding = ai.binding_module()
        actual = self.fingerprints()
        # Independent SourceFingerprints-format fixture: exact same source AST
        # producer SHA values, not enriched fingerprints.json values.
        canonical = {fixture.JAVA: {'file': fixture.JAVA, 'types': [], 'methods': [
            {'className':'example.C','methodName':name,'parameterTypes':[],
             'startLine':line,'endLine':line,'sha256':char*64}
            for name,line,char in [('first',2,'b'),('second',5,'c')]]}}
        expected = binding.Fingerprints(actual.index, self.snapshot, canonical=canonical)
        for node in actual.index['nodes']:
            kind = {'entrypoint':'entry','symbol':'method'}.get(node['kind'])
            if kind:
                item = {'kind':kind,'target':node['id']}
                self.assertEqual(actual.get(item), expected.get(item))
        before = {name:(self.directory/name).read_bytes() for name in
                  ['index.json','fingerprints.json','file-facts.json','fingerprints-manifest.json','snapshot-source.json']}
        result = fixture.analysis.verify(self.args)
        self.assertTrue(result['ok'])
        self.assertEqual(result['summary']['verified'],len(self.data['features']))
        self.assertEqual(self.calls,['file-facts'])
        self.assertEqual(before,{name:(self.directory/name).read_bytes() for name in before})
        self.assertFalse((self.directory/'docbinding-files.json').exists())
        self.assertFalse((self.directory/'docbinding-hashes.json').exists())

    def test_previous_document_lock_is_checked_without_reconfirmation(self):
        ai.doc_status(self.data,self.index,self.snapshot,self.directory,**self.trusted())
        previous=json.loads((self.directory/'ai-doc-lock.json').read_bytes())
        before=copy.deepcopy(previous)
        # Return one fixed real binding module so the confirm spy is effective.
        binding=ai.binding_module()
        with patch.object(ai,'binding_module',return_value=binding), patch.object(binding,'confirm',side_effect=AssertionError('Never reconfirm accepted lock')):
            ai.doc_status(self.data,self.index,self.snapshot,self.directory,previous=previous,**self.trusted())
        self.assertEqual(previous,before)
        self.assertEqual(json.loads((self.directory/'ai-doc-lock.json').read_bytes()),before)
        self.assertEqual(self.calls,['file-facts'])

    def test_missing_trust_never_uses_snapshot_assertions_or_launches(self):
        with self.assertRaisesRegex(ValueError,'Host-pinned'):
            ai.fingerprints(ai.binding_module(),self.index,self.snapshot,self.directory)
        self.assertEqual(self.calls,['file-facts'])

    def test_corrupt_bundle_and_changed_snapshot_fail_closed(self):
        facts=self.directory/'file-facts.json'
        original=facts.read_bytes()
        value=json.loads(original);value['files'][fixture.JAVA]['methods'][0]['sha256']='f'*64
        facts.write_text(json.dumps(value))
        with self.assertRaises(ValueError):self.fingerprints()
        facts.write_bytes(original)
        (self.snapshot/fixture.JAVA).chmod(0o600)
        (self.snapshot/fixture.JAVA).write_text(fixture.TEXT+'\n// changed\n')
        with self.assertRaises(ValueError):self.fingerprints()
        self.assertEqual(self.calls,['file-facts'])

    def test_unavailable_entity_hash_never_substitutes_schema_hash(self):
        data=copy.deepcopy(self.data)
        data['features'][0]['bindings']=[{'role':'table','node':'table:example'}]
        with self.assertRaisesRegex(ValueError,'Unsupported AI docbinding role'):
            ai.doc_status(data,self.index,self.snapshot,self.directory,**self.trusted())
        self.assertEqual(self.calls,['file-facts'])

    def test_missing_or_invalid_method_facts_rejected_without_fallback(self):
        import fingerprint_bundle
        for facts in [{}, {fixture.JAVA:{'supported':False,'methods':[]}},
                      {fixture.JAVA:{'supported':True,'methods':[{'sha256':'bad'}]}}]:
            with self.subTest(facts=facts), patch.object(fingerprint_bundle,'load_bundle',return_value=({},facts)):
                with self.assertRaisesRegex(ValueError,'method facts'):self.fingerprints()
        self.assertEqual(self.calls,['file-facts'])

    def test_legacy_bundle_rejected_without_resealing(self):
        manifest=self.directory/'fingerprints-manifest.json'
        value=json.loads(manifest.read_bytes());value['version']=3
        manifest.write_text(json.dumps(value));before=manifest.read_bytes()
        with self.assertRaises(ValueError):self.fingerprints()
        self.assertEqual(manifest.read_bytes(),before)
        self.assertEqual(self.calls,['file-facts'])


if __name__ == '__main__':unittest.main()
