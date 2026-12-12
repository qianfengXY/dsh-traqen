"""Sub-1MiB fixtures only. No Java, model, runtime bootstrap or corpus."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
from owned_inputs import RawIndex, hash_owned, index_reference, index_summary, read_input_index
from prepare_bundle_test import isolated_bridge
from fingerprint_bundle_test import FingerprintBundleTest


class OwnedInputsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name).resolve()
        self.directory = self.cache / 'build-one'
        self.directory.mkdir()
        self.path = self.directory / 'index.json'
        self.commit = 'a' * 40
        self.index = {'schemaVersion':'0.1','source':{'commit':self.commit},'analyzer':{'version':'fixture'},
                      'nodes':[], 'edges':[], 'diagnostics':[{'code':'XML_SQL_NOT_PARSED'}, {'code':'PRIVATE', 'message':'secret'}]}
        self.path.write_text(json.dumps(self.index))
        self.ai = isolated_bridge()
        privacy = types.ModuleType('_yuanwei_viewer.plugin_privacy')
        privacy.plugin_index = lambda x: {k:v for k,v in x.items() if k != 'secret'}
        self.patch = patch.dict(sys.modules, {'ai_bridge':self.ai,'_yuanwei_viewer.plugin_privacy':privacy})
        self.patch.start(); self.addCleanup(self.patch.stop)

    def receipt(self):
        value = {'schemaVersion':'0.2','sourceCommit':self.commit,'indexRef':index_reference(self.path,self.cache,self.commit),
                 'modelInput':{'sourceCommit':self.commit},'documents':{},'skippedDocuments':[]}
        value['inputDigest'] = self.ai.digest(value)
        return value

    def read(self, value, **changes):
        return read_input_index(value, **{'directory':self.directory,'cache_root':self.cache,'source_commit':self.commit,**changes})

    def test_t96_large_legacy_input_still_rejected(self):
        value = {'schemaVersion': '0.1', 'sourceCommit': self.commit, 'index': self.index,
                 'documents': {'README.md': 'x' * (1024 * 1024)}}
        value['inputDigest'] = self.ai.digest(value)
        with self.assertRaisesRegex(ValueError, 'Legacy input rejected'):
            self.read(value)

    def test_reference_roundtrip_and_host_pin(self):
        value = self.receipt()
        self.assertEqual(self.read(value),self.index)
        with self.assertRaises(ValueError):self.read(value,source_commit='b'*40)
        value['indexRef']['file'] = '../index.json'
        value['inputDigest'] = self.ai.digest({k:v for k,v in value.items() if k!='inputDigest'})
        with self.assertRaises(ValueError):self.read(value)

    def test_raw_tamper_link_and_receipt_digest(self):
        value = self.receipt(); self.path.write_text(json.dumps(self.index)+' ')
        with self.assertRaises(ValueError):self.read(value)
        value = self.receipt(); value['documents']['README.md']='tampered'
        with self.assertRaises(ValueError):self.read(value)
        self.path.unlink(); self.path.symlink_to(self.cache/'outside')
        value = {**value, 'documents': {}}
        with self.assertRaises(ValueError):self.read(value)

    def test_verified_token_reuses_parse_and_detects_mutation(self):
        token = RawIndex(self.path,self.cache)
        with patch('owned_inputs.read_owned_code_index',side_effect=AssertionError('must not parse again')):
            self.assertEqual(token.validate(self.path,self.cache)[0],self.index)
        with self.assertRaises(TypeError):token.index['nodes'].append({'id':'tamper'})
        self.assertEqual(token.validate(self.path,self.cache)[0],self.index)

    def test_duplicate_keys_and_byte_budget(self):
        self.path.write_text('{"source":{},"source":{}}')
        with self.assertRaises(ValueError):RawIndex(self.path,self.cache)
        with self.assertRaises(ValueError):hash_owned(self.path,self.cache,4)

    def test_summary_is_small_allowlisted_and_commit_pinned(self):
        result=index_summary(self.index,self.commit)
        self.assertEqual(result['projectBoundaryWarnings'],[{'code':'XML_SQL_NOT_PARSED','count':1}])
        self.assertLess(len(json.dumps(result)),1024)
        self.assertNotIn('secret',json.dumps(result))
        with self.assertRaises(ValueError):index_summary(self.index,'b'*40)

    def test_cross_commit_accepted_reference_uses_owned_baseline_directory(self):
        tree=ast.parse((PLUGIN/'ai_bridge.py').read_text())
        names={'accepted_features','input_artifact','json_file','matches_input_digest'}
        self.ai.__dict__.update(read_input_index=read_input_index,MAX_INDEX=64*1024*1024,MAX_FEATURES=64*1024*1024)
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),'baseline-fixture','exec'),self.ai.__dict__)
        value=self.receipt();(self.directory/'ai-input.json').write_text(json.dumps(value))
        repo=str(self.cache/'repo');new_commit='b'*40
        current=self.cache/'build-current';current.mkdir()
        (current/'snapshot-source.json').write_text(json.dumps({'version':1,'root':repo,'commit':new_commit}))
        pointer = self.cache / 'ai-last-good.json'
        raw = json.dumps({'version':1,'root':repo,'sourceCommit':self.commit,'buildId':self.directory.name})
        (self.directory/'ai-features.json').write_text(json.dumps({'source':{'indexCommit':self.commit}}))
        (self.directory/'ai-doc-lock.json').write_text('{}')
        (self.directory/'ai-feature-status.json').write_text(json.dumps({'source':{'indexCommit':self.commit},'summary':{'pending':0},'errors':[]}))
        plugin=types.SimpleNamespace(_inside=lambda p,c:Path(p))
        def load():
            return self.ai.accepted_features(plugin,self.cache,current,{'source':{'commit':new_commit}},repo,include_directory=True)
        for size in (87587, 225217, 2 * 1024 * 1024):
            with self.subTest(pointer_bytes=size):
                pointer.write_text(raw.ljust(size))
                baseline = load()
                self.assertEqual(baseline[-1],self.directory)
                self.assertEqual(baseline[1]['index']['source']['commit'],self.commit)
                self.assertEqual(self.ai.input_artifact(baseline[1]),value)
        pointer.write_text(raw.ljust(2 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, 'input size limit'):
            load()
        with self.assertRaises(ValueError):self.read(value,directory=current,source_commit=new_commit)

    def test_receipt_counts_utf8_stream_without_encoded(self):
        value=self.receipt();value['modelInput']['text']='中文🙂'*40
        expected=len(self.ai.encoded(value['modelInput']))
        self.ai.encoded=lambda _value: (_ for _ in ()).throw(AssertionError('whole byte copy'))
        self.assertEqual(self.ai.prepare_receipt(value)['sourceBytes'],expected)


class BorrowedBundleTest(FingerprintBundleTest):
    def test_borrowed_raw_never_reparses_but_proof_stays_checked(self):
        token=RawIndex(self.index,self.cache)
        with patch('owned_inputs.read_owned_code_index',side_effect=AssertionError('duplicate parse')):
            self.assertEqual(self.load(raw_index=token),(self.output_value,self.facts_value))
            self.proof.write_text('{}')
            self.rejected(raw_index=token)

    def test_projection_cannot_replace_attestation_or_resign_bundle(self):
        token = RawIndex(self.index, self.cache)
        projection = copy.deepcopy(token.index)
        projection['nodes'].append({'id': 'projected'})
        with self.assertRaises(TypeError):
            token.index = projection
        # A projected graph on disk has a different raw identity; the existing
        # manifest must reject it, not silently sign the new projection.
        self.index.write_text(json.dumps(projection))
        self.rejected(raw_index=token)
        self.rejected()


class ProducerPolicyTest(unittest.TestCase):
    def functions(self):
        import argparse,re,stat
        tree=ast.parse((PLUGIN/'product_incremental.py').read_text())
        names={'heap_limit','java_run'}
        env=dict(argparse=argparse,re=re,stat=stat,os=os,Path=Path,RUNTIME=Path('/not-executed'))
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),'producer-fixture','exec'),env)
        return env

    def test_main_releases_current_graph_before_old_load(self):
        import argparse, re, contextlib, io
        tree=ast.parse((PLUGIN/'product_incremental.py').read_text())
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        live=[]; events=[]
        class Graph(dict):
            def __del__(self): live.remove(id(self))
        class Token:
            def __init__(self,path,cache):
                if live: raise AssertionError('new and old graph retained together')
                self.index=Graph(source={'commit':'a'*40},analyzer={'version':'test'},nodes=[],edges=[],diagnostics=[])
                live.append(id(self.index));events.append(Path(path).parent.name)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();current=root/'build-current';old=root/'build-old'
            for directory in (current,old):
                (directory/'snapshot').mkdir(parents=True);(directory/'index.json').write_text('{}')
            snapshot=types.ModuleType('snapshot');snapshot.repository_context=lambda p:(p,'')
            env=dict(argparse=argparse,re=re,Path=Path,RawIndex=Token,index_summary=index_summary,
                     heap_limit=self.functions()['heap_limit'],fingerprints=lambda *a,**kw:({}, {}),
                     _atomic_json=lambda p,v,c:events.append(p.name),json=json)
            exec(compile(ast.Module(body=[main],type_ignores=[]),'main-fixture','exec'),env)
            argv=['producer','facts','--repo',str(root),'--commit','a'*40,'--directory',str(current),'--cache',str(root),
                  '--java','never-run','--previous-build','build-old','--previous-commit','a'*40]
            with patch.object(sys,'argv',argv),patch.dict(sys.modules,{'snapshot':snapshot}),contextlib.redirect_stdout(io.StringIO()):env['main']()
            self.assertEqual(events,['build-current','index-summary.json','build-old'])
            self.assertEqual(live,[])

    def test_heap_positive_bounded_and_only_normal_exit_receipts(self):
        env=self.functions()
        for heap in ('2g','4g','6g','8g','16g'):self.assertEqual(env['heap_limit'](heap),heap)
        for heap in ('0g','-1g','1m','1000g','8g -Xmx32g'):
            with self.assertRaises(Exception):env['heap_limit'](heap)
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp).resolve();saved=[]
            env['save_receipt']=lambda *a:saved.append(a)
            for status,code in [('timeout',1),('cancelled',1),('failed',-9),('failed',None),('failed',0)]:
                env['run_owned_java']=lambda *a,s=status,c=code,**kw:dict(status=s,returncode=c,diagnostic=None)
                with self.assertRaises(RuntimeError):env['java_run']('not-java',[],cache,'4g')
            self.assertEqual(saved,[])
            env['run_owned_java']=lambda *a,**kw:dict(status='failed',returncode=1,diagnostic=None)
            with self.assertRaises(RuntimeError):env['java_run']('not-java',[],cache,'4g')
            self.assertEqual(len(saved),1)

if __name__=='__main__':unittest.main()
