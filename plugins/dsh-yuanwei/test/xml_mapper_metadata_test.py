#!/usr/bin/env python3
"""Bounded, self-owned temporary Git fixtures; no application/corpus execution."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
import xml_mapper_metadata as metadata
from snapshot import git_environment, repository_options, snapshot


SENTINEL = 'SQL_BODY_MUST_NEVER_ESCAPE_0871'
CONFIG_SENTINEL = 'CONFIG_VALUE_MUST_NEVER_ESCAPE_3197'
DOCTYPE = ('<!DOCTYPE mapper PUBLIC "-//mybatis.org//DTD Mapper 3.0//EN" '
           '"http://mybatis.org/dtd/mybatis-3-mapper.dtd">')
JAVA_SOURCE = b'package sample; public interface Mapper { void find(); }\n'


def mapper(body='', namespace='sample.Mapper', doctype=''):
    return (f'<?xml version="1.0" encoding="UTF-8"?>{doctype}'
            f'<mapper namespace="{namespace}">{body}</mapper>').encode('utf8')


class Fixture:
    def __init__(self, parent):
        self.repo = parent / 'source'
        self.repo.mkdir()
        self.git('init', '--quiet', '--template=', '--object-format=sha1')
        self.put('src/main/java/sample/Mapper.java', JAVA_SOURCE)

    def git(self, *arguments):
        env = git_environment()
        env.update(GIT_AUTHOR_NAME='Metadata Fixture', GIT_AUTHOR_EMAIL='fixture@invalid.example',
                   GIT_COMMITTER_NAME='Metadata Fixture', GIT_COMMITTER_EMAIL='fixture@invalid.example',
                   GIT_AUTHOR_DATE='2026-01-01T00:00:00Z', GIT_COMMITTER_DATE='2026-01-01T00:00:00Z')
        result = subprocess.run(['git', *repository_options(self.repo), '-C', str(self.repo), *arguments],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=env, check=True, timeout=10)
        return result.stdout.decode('utf8').strip()

    def put(self, relative, content):
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode('utf8'))
        return target

    def commit(self):
        self.git('add', '--all')
        self.git('commit', '--quiet', '--allow-empty', '-m', 'isolated metadata fixture')
        return self.git('rev-parse', 'HEAD')


class MapperMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='t87-xml-metadata-test-')
        self.base = Path(self.temporary.name).resolve(strict=True)
        self.fixture = Fixture(self.base)

    def tearDown(self):
        self.temporary.cleanup()

    def error(self, reason, function, *arguments, **keywords):
        with self.assertRaises(metadata.MetadataError) as caught:
            function(*arguments, **keywords)
        self.assertEqual(reason, caught.exception.reason)
        self.assertEqual(reason, str(caught.exception))
        self.assertNotIn(SENTINEL, str(caught.exception))

    def test_exact_schema_counts_direct_children_and_stable_order(self):
        first = mapper('<delete id="remove">' + SENTINEL + '</delete>'
                       '<sql id="fragment"><select id="notDirect">ignored</select></sql>'
                       '<insert id="add"/><select id="find"/><update id="change"/>')
        second = mapper('<select id="zeta"/>', namespace='sample.Other')
        self.fixture.put('src/main/resources/sql/ZMapper.xml', second)
        self.fixture.put('src/main/resources/sql/AMapper.xml', first)
        commit = self.fixture.commit()
        result = metadata.collect_metadata(self.fixture.repo, commit)
        self.assertEqual({'version', 'sourceCommit', 'javaManifestSha256', 'mapperFileCount',
                          'statementCount', 'mappers'}, set(result))
        self.assertEqual((1, commit, 2, 5), (result['version'], result['sourceCommit'],
                                         result['mapperFileCount'], result['statementCount']))
        self.assertEqual(['src/main/resources/sql/AMapper.xml', 'src/main/resources/sql/ZMapper.xml'],
                         [entry['file'] for entry in result['mappers']])
        self.assertEqual([{'id': 'add', 'kind': 'insert'}, {'id': 'change', 'kind': 'update'},
                          {'id': 'find', 'kind': 'select'}, {'id': 'remove', 'kind': 'delete'}],
                         result['mappers'][0]['statements'])
        self.assertEqual(hashlib.sha256(first).hexdigest(), result['mappers'][0]['sha256'])
        for entry in result['mappers']:
            self.assertEqual({'file', 'sha256', 'namespace', 'statements'}, set(entry))
            for statement in entry['statements']:
                self.assertEqual({'id', 'kind'}, set(statement))
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertEqual(result, metadata.collect_metadata(self.fixture.repo, commit))

    def test_standard_doctype_utf8_bom_escapes_and_chinese_sql_no_io(self):
        raw = b'\xef\xbb\xbf' + mapper(
            '<!-- ' + CONFIG_SENTINEL + ' -->'
            '<select id="f&#105;nd" resultType="' + CONFIG_SENTINEL + '">'
            'SELECT 中文 FROM 数据 WHERE a &lt; b AND c &gt; d AND x &amp; y '
            '&quot;z&quot; &apos;q&apos; &#65; &#x42; ' + SENTINEL +
            '<![CDATA[<insert id="notAStatement"> &custom; ]]></select>', doctype=DOCTYPE)
        with mock.patch('builtins.open', side_effect=AssertionError('no external reads')), \
                mock.patch('socket.socket', side_effect=AssertionError('no network')):
            parsed = metadata.mapper_metadata(raw)
        self.assertEqual({'namespace': 'sample.Mapper', 'statements': [{'id': 'find', 'kind': 'select'}]}, parsed)
        self.assertNotIn(SENTINEL, json.dumps(parsed))
        self.assertNotIn(CONFIG_SENTINEL, json.dumps(parsed))
        self.assertNotIn('中文', json.dumps(parsed, ensure_ascii=False))

    def test_nonmapper_root_stops_immediately_and_resources_have_no_whitelist(self):
        self.fixture.put('pom.xml', '<project secret="' + CONFIG_SENTINEL + '">bad unfinished <')
        self.fixture.put('src/main/resources/application.xml',
                         '<configuration>' + CONFIG_SENTINEL + '<malformed')
        self.fixture.put('ordinary/resources/arbitrary-name.xml', mapper('<select id="find"/>'))
        commit = self.fixture.commit()
        result = metadata.collect_metadata(self.fixture.repo, commit)
        self.assertEqual((1, 1), (result['mapperFileCount'], result['statementCount']))
        self.assertEqual('ordinary/resources/arbitrary-name.xml', result['mappers'][0]['file'])
        self.assertNotIn(CONFIG_SENTINEL, json.dumps(result))

    def test_empty_xml_set_is_legitimate(self):
        commit = self.fixture.commit()
        result = metadata.collect_metadata(self.fixture.repo, commit)
        self.assertEqual((0, 0, []), (result['mapperFileCount'], result['statementCount'], result['mappers']))

    def test_entities_external_internal_parameter_and_unknown_are_rejected(self):
        inputs = [
            '<!DOCTYPE mapper [<!ENTITY x "' + SENTINEL + '">]><mapper namespace="x.Y">&x;</mapper>',
            '<!DOCTYPE mapper [<!ENTITY x SYSTEM "file:///nonexistent-secret">]>'
            '<mapper namespace="x.Y"><select id="find">&x;</select></mapper>',
            '<!DOCTYPE mapper [<!ENTITY % x SYSTEM "https://invalid.example/private">%x;]>'
            '<mapper namespace="x.Y"/>',
        ]
        for raw in inputs:
            with self.subTest(raw=raw[:25]):
                self.error('entity_forbidden', metadata.mapper_metadata, raw.encode('utf8'))
        self.error('invalid_xml', metadata.mapper_metadata,
                   b'<mapper namespace="x.Y"><select id="find">&custom;</select></mapper>')

    def test_nonstandard_doctype_is_explicitly_unsupported_without_network(self):
        raw = mapper('<select id="find"/>', doctype='<!DOCTYPE mapper SYSTEM "http://127.0.0.1:9/x">')
        with mock.patch('socket.socket', side_effect=AssertionError('no network')):
            self.error('unsupported_doctype', metadata.mapper_metadata, raw)
        self.error('unsupported_doctype', metadata.mapper_metadata,
                   b'<!DOCTYPE mapper []><mapper namespace="x.Y"/>')

    def test_bad_mapper_never_becomes_zero_xml(self):
        for raw in [b'<mapper namespace="sample.Mapper"><select id="find">', b'not xml', b'',
                    b'<mapper namespace="sample.Mapper"/><mapper namespace="sample.Other"/>']:
            with self.subTest(raw=raw[:30]):
                self.error('invalid_xml', metadata.mapper_metadata, raw)
        self.fixture.put('bad.xml', b'<mapper namespace="sample.Mapper"><select id="find">')
        commit = self.fixture.commit()
        self.error('invalid_xml', metadata.collect_metadata, self.fixture.repo, commit)

    def test_namespace_id_validation_and_duplicate_ids(self):
        invalid = [mapper('<select/>'), mapper('<select id="bad-id"/>'), mapper(namespace='SQL body'),
                   mapper('<select id="find"/><update id="find"/>'),
                   b'<mapper xmlns="urn:configuration" namespace="sample.Mapper"/>',
                   b'<x:mapper xmlns:x="urn:test" namespace="sample.Mapper"/>',
                   b'<mapper namespace="sample.\xe6\xb1\x89\xe5\xad\x97"/>']
        for raw in invalid:
            with self.subTest(raw=raw[:40]):
                self.error('invalid_mapper', metadata.mapper_metadata, raw)
        self.assertEqual('sample.Outer$Inner', metadata.mapper_metadata(
            mapper('<select id="_find$2"/>', namespace='sample.Outer$Inner'))['namespace'])

    def test_database_id_variants_count_every_tag_without_exporting_database_id(self):
        first_database = 'DB_VARIANT_PRIVATE_SENTINEL_9041'
        second_database = 'DB_VARIANT_PRIVATE_SENTINEL_9042'
        self.fixture.put('resources/mapper.xml', mapper(
            '<select id="selectLogSum">' + SENTINEL + '</select>'
            '<select id="selectLogSum" databaseId="' + first_database + '">' + SENTINEL + '</select>'
            '<select id="selectLogSum" databaseId="' + second_database + '">' + SENTINEL + '</select>'))
        commit = self.fixture.commit()
        output = self.base / 'database-variants.json'
        result = metadata.write_metadata(self.fixture.repo, commit, output)
        self.assertEqual((1, 3), (result['mapperFileCount'], result['statementCount']))
        self.assertEqual([{'id': 'selectLogSum', 'kind': 'select'}] * 3, result['mappers'][0]['statements'])
        self.assertEqual({'version', 'sourceCommit', 'javaManifestSha256', 'mapperFileCount',
                          'statementCount', 'mappers'}, set(result))
        exported = output.read_text('utf8')
        for forbidden in [first_database, second_database, 'databaseId', SENTINEL]:
            self.assertNotIn(forbidden, exported)
        self.assertEqual(result, metadata.collect_metadata(self.fixture.repo, commit))

    def test_duplicate_statement_id_same_database_id_is_rejected(self):
        for body in ['<select id="find" databaseId="mysql"/><select id="find" databaseId="mysql"/>',
                     '<select id="find" databaseId="mysql"/><select id="find" databaseId="my&#115;ql"/>',
                     '<select id="find"/><select id="find"/>']:
            self.error('invalid_mapper', metadata.mapper_metadata, mapper(body))

    def test_duplicate_statement_id_different_kind_same_database_id_is_rejected(self):
        self.error('invalid_mapper', metadata.mapper_metadata, mapper(
            '<select id="find" databaseId="mysql"/><delete id="find" databaseId="mysql"/>'))

    def test_database_id_comparison_is_exact_and_bounded(self):
        parsed = metadata.mapper_metadata(mapper(
            '<select id="find" databaseId="mysql"/><select id="find" databaseId=" mysql"/>'))
        self.assertEqual([{'id': 'find', 'kind': 'select'}] * 2, parsed['statements'])
        self.error('limit_exceeded', metadata.mapper_metadata, mapper(
            '<select id="find" databaseId="' + 'x' * 257 + '"/>'))

    def test_unsupported_encoding_is_not_silently_ignored(self):
        for raw in [mapper().decode('utf8').encode('utf-16'),
                    b'<?xml version="1.0" encoding="ISO-8859-1"?><mapper namespace="x.Y"/>']:
            self.error('unsupported_encoding', metadata.mapper_metadata, raw)

    def test_parser_byte_depth_element_statement_and_identifier_limits(self):
        cases = [
            (mapper(), replace(metadata.Limits(), max_xml_bytes=10)),
            (mapper('<sql><if><if/></if></sql>'), replace(metadata.Limits(), max_depth=3)),
            (mapper('<sql/><sql/>'), replace(metadata.Limits(), max_elements=2)),
            (mapper('<select id="one"/><update id="two"/>'),
             replace(metadata.Limits(), max_statements_per_mapper=1)),
        ]
        for raw, limits in cases:
            with self.subTest(limits=limits):
                self.error('limit_exceeded', metadata.mapper_metadata, raw, limits=limits)
        self.error('invalid_mapper', metadata.mapper_metadata, mapper(),
                   limits=replace(metadata.Limits(), max_namespace_chars=3))
        self.error('invalid_mapper', metadata.mapper_metadata, mapper('<select id="longName"/>'),
                   limits=replace(metadata.Limits(), max_identifier_chars=3))

    def test_limits_cannot_disable_or_raise_protocol_hard_caps(self):
        for changes in [dict(max_xml_bytes=0), dict(max_depth=True),
                        dict(max_output_bytes=2 * 1024 * 1024 + 1), dict(max_mapper_files=10001)]:
            self.error('invalid_arguments', metadata.mapper_metadata, mapper(),
                       limits=replace(metadata.Limits(), **changes))

    def test_worktree_output_must_also_stay_outside_shared_git_metadata(self):
        commit = self.fixture.commit()
        selected = self.base / 'selected-worktree'
        self.fixture.git('worktree', 'add', '--quiet', '--detach', str(selected), commit)
        self.error('unsafe_output', metadata.write_metadata, selected, commit,
                   self.fixture.repo / '.git/not-a-source-output.json')
        result = metadata.write_metadata(selected, commit, self.base / 'worktree-metadata.json')
        self.assertEqual(commit, result['sourceCommit'])

    def test_fixed_commit_and_project_prefix_not_dirty_workspace(self):
        self.fixture.put('module/src/main/java/sample/Inside.java', b'class Inside {}\n')
        xml = mapper('<select id="oldMethod">' + SENTINEL + '</select>')
        self.fixture.put('module/config/mapper.xml', xml)
        self.fixture.put('module-other/config/mapper.xml', mapper('<select id="outside"/>'))
        self.fixture.put('module/src/generated/java/Ignored.java', b'class Ignored {}\n')
        first_commit = self.fixture.commit()
        self.fixture.put('module/config/mapper.xml', mapper('<delete id="newMethod"/>'))
        self.fixture.commit()
        self.fixture.put('module/config/mapper.xml', 'not XML dirty ' + SENTINEL)
        self.fixture.put('module/src/main/java/sample/Inside.java', b'dirty not Java')
        result = metadata.collect_metadata(self.fixture.repo / 'module', first_commit)
        self.assertEqual((1, 1), (result['mapperFileCount'], result['statementCount']))
        self.assertEqual('module/config/mapper.xml', result['mappers'][0]['file'])
        self.assertEqual([{'id': 'oldMethod', 'kind': 'select'}], result['mappers'][0]['statements'])
        expected = hashlib.sha256(b'module/src/main/java/sample/Inside.java\0' +
                                  hashlib.sha256(b'class Inside {}\n').hexdigest().encode('ascii') + b'\n').hexdigest()
        self.assertEqual(expected, result['javaManifestSha256'])
        self.assertEqual(hashlib.sha256(xml).hexdigest(), result['mappers'][0]['sha256'])

    def test_java_manifest_recomputed_from_actual_java_only_snapshot(self):
        self.fixture.put('src/test/java/sample/ZTest.java', b'class ZTest {}\n')
        self.fixture.put('nested/src/main/java/sample/Other.java', b'class Other {}\r\n')
        self.fixture.put('src/main/java/sample/\ue000.java', b'class UnicodeBmp {}\n')
        self.fixture.put('src/main/java/sample/\U00010000.java', b'class UnicodeSupplementary {}\n')
        self.fixture.put('src/generated/java/Excluded.java', b'class Excluded {}\n')
        self.fixture.put('src/main/resources/mapper.xml', mapper('<select id="find"/>'))
        commit = self.fixture.commit()
        result = metadata.collect_metadata(self.fixture.repo, commit)
        destination = self.base / 'snapshot'
        snapshot(self.fixture.repo, commit, destination)
        actual = hashlib.sha256()
        paths = sorted(destination.rglob('*.java'), key=lambda p: p.relative_to(destination).as_posix().encode('utf8'))
        self.assertEqual(5, len(paths))
        # U+E000 precedes U+10000 in unsigned UTF-8, unlike Java UTF-16 String order.
        self.assertLess([p.name for p in paths].index('\ue000.java'), [p.name for p in paths].index('\U00010000.java'))
        for path in paths:
            relative = path.relative_to(destination).as_posix()
            actual.update(relative.encode('utf8') + b'\0' + hashlib.sha256(path.read_bytes()).hexdigest().encode('ascii') + b'\n')
        self.assertEqual(actual.hexdigest(), result['javaManifestSha256'])
        self.assertEqual([], list(destination.rglob('*.xml')))
        # Restore permissions only within this fixture for TemporaryDirectory cleanup.
        for directory in sorted(destination.rglob('*'), reverse=True):
            if directory.is_dir():
                directory.chmod(0o700)
        destination.chmod(0o700)

    def test_xml_symlink_rejected_without_reading_target(self):
        secret = self.base / 'secret.xml'
        secret.write_bytes(mapper('<select id="secret"/>'))
        (self.fixture.repo / 'link.xml').symlink_to(secret)
        commit = self.fixture.commit()
        self.error('unsupported_blob', metadata.collect_metadata, self.fixture.repo, commit)

    def test_java_symlink_excluded_from_manifest_like_snapshot(self):
        link = self.fixture.repo / 'src/main/java/sample/Linked.java'
        link.symlink_to(self.base / 'missing-secret.java')
        commit = self.fixture.commit()
        result = metadata.collect_metadata(self.fixture.repo, commit)
        expected = hashlib.sha256(b'src/main/java/sample/Mapper.java\0' +
                                  hashlib.sha256(JAVA_SOURCE).hexdigest().encode('ascii') + b'\n').hexdigest()
        self.assertEqual(expected, result['javaManifestSha256'])

    def test_selected_repo_symlink_and_unsafe_committed_path_rejected(self):
        self.fixture.put('bad\\name.xml', mapper())
        commit = self.fixture.commit()
        self.error('unsafe_path', metadata.collect_metadata, self.fixture.repo, commit)
        alias = self.base / 'repo-alias'
        alias.symlink_to(self.fixture.repo, target_is_directory=True)
        self.error('unsafe_path', metadata.collect_metadata, alias, commit)

    def test_fixed_commit_validation(self):
        commit = self.fixture.commit()
        for invalid in ['HEAD', commit.upper(), commit + '^', '0' * 39, '../' + SENTINEL]:
            self.error('invalid_commit', metadata.collect_metadata, self.fixture.repo, invalid)
        blob_oid = self.fixture.git('rev-parse', commit + ':src/main/java/sample/Mapper.java')
        self.error('invalid_commit', metadata.collect_metadata, self.fixture.repo, blob_oid)

    def test_alternate_object_stores_rejected(self):
        commit = self.fixture.commit()
        alternate = self.fixture.repo / '.git/objects/info/alternates'
        alternate.write_text('/nonexistent/' + CONFIG_SENTINEL + '\n', encoding='utf8')
        self.error('unsupported_object_store', metadata.collect_metadata, self.fixture.repo, commit)

    def test_repo_filters_generators_and_credentials_are_not_executed(self):
        self.fixture.put('.gitattributes', '*.xml filter=fixture export-ignore\n*.java filter=fixture export-subst\n')
        self.fixture.put('src/main/resources/mapper.xml', mapper('<select id="find">' + SENTINEL + '</select>'))
        commit = self.fixture.commit()
        marker = self.base / 'must-not-exist'
        command = '!touch "' + str(marker) + '"; false'
        self.fixture.git('config', 'filter.fixture.clean', command)
        self.fixture.git('config', 'filter.fixture.smudge', command)
        self.fixture.git('config', 'credential.helper', command)
        self.fixture.put('generator.py', 'raise RuntimeError("' + SENTINEL + '")')
        result = metadata.collect_metadata(self.fixture.repo, commit)
        self.assertEqual(1, result['statementCount'])
        self.assertFalse(marker.exists())
        self.assertNotIn(SENTINEL, json.dumps(result))

    def test_tree_and_aggregate_and_output_limits_fail_explicitly(self):
        self.fixture.put('one.xml', mapper('<select id="one"/>'))
        self.fixture.put('two.xml', mapper('<select id="two"/>'))
        commit = self.fixture.commit()
        for changes in [dict(max_tree_bytes=10), dict(max_tree_entries=1), dict(max_path_bytes=8),
                        dict(max_xml_files=1), dict(max_total_xml_bytes=10), dict(max_java_blob_bytes=10),
                        dict(max_total_java_bytes=10), dict(max_mapper_files=1), dict(max_statements=1),
                        dict(max_output_bytes=20)]:
            with self.subTest(changes=changes):
                reason = 'unsafe_path' if 'max_path_bytes' in changes else 'limit_exceeded'
                self.error(reason, metadata.collect_metadata, self.fixture.repo, commit,
                           limits=replace(metadata.Limits(), **changes))
        out = self.base / 'no-output.json'
        self.error('limit_exceeded', metadata.write_metadata, self.fixture.repo, commit, out,
                   limits=replace(metadata.Limits(), max_output_bytes=20))
        self.assertFalse(out.exists())

    def test_exclusive_output_mode_no_overwrite_source_or_links(self):
        self.fixture.put('mapper.xml', mapper('<select id="find">' + SENTINEL + '</select>'))
        commit = self.fixture.commit()
        output = self.base / 'metadata.json'
        result = metadata.write_metadata(self.fixture.repo, commit, output)
        self.assertEqual(0o600, stat.S_IMODE(output.stat().st_mode))
        self.assertEqual(result, json.loads(output.read_text('utf8')))
        self.assertLessEqual(output.stat().st_size, 2 * 1024 * 1024)
        self.assertNotIn(SENTINEL, output.read_text('utf8'))
        self.error('output_exists', metadata.write_metadata, self.fixture.repo, commit, output)
        self.error('unsafe_output', metadata.write_metadata, self.fixture.repo, commit,
                   self.fixture.repo / 'inside.json')
        linked_parent = self.base / 'linked-parent'
        linked_parent.symlink_to(self.fixture.repo, target_is_directory=True)
        self.error('unsafe_output', metadata.write_metadata, self.fixture.repo, commit,
                   linked_parent / 'escaped.json')
        link = self.base / 'out-link.json'
        link.symlink_to(self.base / 'missing-target')
        self.error('unsafe_output', metadata.write_metadata, self.fixture.repo, commit, link)
        self.assertFalse((self.fixture.repo / 'inside.json').exists())
        self.assertFalse((self.base / 'missing-target').exists())

    def test_cli_writes_when_fchmod_is_absent(self):
        self.fixture.put('mapper.xml', mapper('<select id="find">' + SENTINEL + '</select>'))
        commit = self.fixture.commit()
        output = self.base / 'no-fchmod-cli.json'
        # Execute the actual __main__ CLI in a child with fchmod removed, as on
        # Windows; no substitute writer or swallowed permission exception.
        program = ('import os,sys,runpy; from pathlib import Path; '
                   'script=sys.argv.pop(1); sys.path.insert(0,str(Path(script).parent)); '
                   'os.__dict__.pop("fchmod",None); runpy.run_path(script,run_name="__main__")')
        result = subprocess.run([sys.executable, '-c', program, str(PLUGIN / 'xml_mapper_metadata.py'),
                                 '--repo', str(self.fixture.repo), '--commit', commit, '--out', str(output)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
        self.assertEqual((0, b'', b''), (result.returncode, result.stdout, result.stderr))
        self.assertEqual(1, json.loads(output.read_bytes())['statementCount'])
        if os.name != 'nt':
            self.assertEqual(0o600, stat.S_IMODE(output.stat().st_mode))
        self.assertNotIn(SENTINEL, output.read_text('utf8'))

    def test_missing_fchmod_uses_guarded_chmod_and_does_not_swallow_failure(self):
        commit = self.fixture.commit()
        output = self.base / 'chmod-fallback.json'
        real_chmod = os.chmod
        with mock.patch.dict(os.__dict__):
            os.__dict__.pop('fchmod', None)
            with mock.patch.object(os, 'chmod', wraps=real_chmod) as chmod:
                result = metadata.write_metadata(self.fixture.repo, commit, output)
                chmod.assert_called_once_with(output, 0o600)
            self.assertEqual(commit, result['sourceCommit'])
            with mock.patch.object(os, 'chmod', side_effect=OSError(SENTINEL)):
                self.error('output_failure', metadata.write_metadata, self.fixture.repo, commit,
                           self.base / 'chmod-failure.json')

    def test_cli_success_and_fixed_errors_never_print_paths_sql_or_git_stderr(self):
        self.fixture.put('mapper.xml', mapper('<select id="find">' + SENTINEL + '</select>'))
        commit = self.fixture.commit()
        output = self.base / 'cli.json'
        command = [sys.executable, str(PLUGIN / 'xml_mapper_metadata.py')]
        result = subprocess.run([*command, '--repo', str(self.fixture.repo), '--commit', commit, '--out', str(output)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False)
        self.assertEqual((0, b'', b''), (result.returncode, result.stdout, result.stderr))
        self.assertEqual(1, json.loads(output.read_bytes())['statementCount'])
        bad_arguments = [
            ['--repo', str(self.fixture.repo), '--commit', SENTINEL, '--out', str(output)],
            ['--unknown', CONFIG_SENTINEL],
            ['--repo', str(self.base / SENTINEL), '--commit', commit, '--out', str(output)],
        ]
        for arguments in bad_arguments:
            result = subprocess.run([*command, *arguments], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=15, check=False)
            self.assertEqual(1, result.returncode)
            self.assertEqual(b'', result.stdout)
            self.assertRegex(result.stderr.decode('ascii'), r'\Axml-metadata: [a-z_]+\n\Z')
            for forbidden in [SENTINEL, CONFIG_SENTINEL, str(self.base), 'Traceback', 'fatal:']:
                self.assertNotIn(forbidden, result.stderr.decode('ascii'))


if __name__ == '__main__':
    unittest.main()
