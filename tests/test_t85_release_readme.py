"""Bounded README export tests: own temporary files, no release/build/corpus access.

Run: python3 -B -m unittest discover -s tests -p test_t85_release_readme.py -v
"""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRY = Path('bin/render-release-readme.py')
spec = importlib.util.spec_from_file_location('t85_release_readme', ROOT / ENTRY)
readme = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readme)


class ReleaseReadmeTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='t85-readme-')
        self.root = Path(self.temporary.name).resolve()
        # Verify the exact, self-owned cleanup root before registering removal.
        self.assertEqual(self.root.parent, Path(tempfile.gettempdir()).resolve())
        self.assertTrue(self.root.name.startswith('t85-readme-'))
        self.addCleanup(self.temporary.cleanup)

    def cli(self, *args, source_root=ROOT):
        return subprocess.run([sys.executable, '-B', str(source_root / ENTRY), *map(str, args)],
                              cwd=self.root, capture_output=True, timeout=10)

    def mirror_sources(self):
        """Only the new renderer/template and manifest; no historical export state."""
        mirror = self.root / 'source'
        for relative in (ENTRY, readme.TEMPLATE, readme.MANIFEST):
            target = mirror / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / relative).read_bytes())
        return mirror

    def test_rendered_support_matches_plugin_contract(self):
        rendered = readme.render_readme()
        plugin = (ROOT / 'plugins/dsh-yuanwei/README.md').read_text(encoding='utf-8')
        for text in (rendered, plugin):
            prose = readme.plain_markdown(text)
            self.assertIn(readme.MYBATIS_SUPPORT, prose)
            self.assertIn(readme.XML_LIMITATION, prose)
        readme.validate_readme(rendered)
        self.assertNotIn('覆盖', rendered.split('## 已知局限与隐私边界')[1].splitlines()[2])
        self.assertNotIn('${', rendered)

    def test_root_and_package_readmes_render_and_check_in_temporary_stage(self):
        mirror = self.mirror_sources()
        originals = {path: (path.read_bytes(), path.stat().st_mtime_ns)
                     for path in mirror.rglob('*') if path.is_file()}
        stage = self.root / 'stage'
        package = stage / 'plugins/dsh-yuanwei'
        package.mkdir(parents=True)
        result = self.cli('--output', stage / 'README.md', source_root=mirror)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'README rendered' + os.linesep.encode('ascii'))
        # The audited public build copies the root README into the package.
        (package / 'README.md').write_bytes((stage / 'README.md').read_bytes())
        for path in (stage / 'README.md', package / 'README.md'):
            result = self.cli('--check', path, source_root=mirror)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, b'README check passed' + os.linesep.encode('ascii'))
            self.assertEqual(path.read_bytes(), readme.render_readme().encode('utf-8'))
        self.assertEqual({path: (path.read_bytes(), path.stat().st_mtime_ns)
                          for path in originals}, originals)
        self.assertEqual(sorted(path.relative_to(stage).as_posix()
                                for path in stage.rglob('*') if path.is_file()),
                         ['README.md', 'plugins/dsh-yuanwei/README.md'])

    def test_stdout_is_deterministic_utf8_and_does_not_write(self):
        for _ in range(2):
            result = self.cli('--stdout')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, readme.render_readme().encode('utf-8'))
            self.assertEqual(result.stderr, b'')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_metadata_comes_from_manifest_not_old_release(self):
        mirror = self.mirror_sources()
        manifest_path = mirror / readme.MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['version'] = '0.1.99-test'
        manifest['engines']['dsh'] = '>=0.2.2-rc.4 <0.2.3-0'
        manifest['engines']['node'] = '>=24.10.0'
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        result = self.cli('--stdout', source_root=mirror)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = result.stdout.decode('utf-8')
        self.assertIn('dsh-traqen-0.1.99-test.tgz', text)
        self.assertIn('>=0.2.2-rc.4 <0.2.3-0', text)
        self.assertIn('>=24.10.0', text)
        self.assertNotIn('dsh-traqen-0.1.5.tgz', text)

    def test_generic_coverage_is_rejected_even_with_correct_limit_and_support(self):
        for claim in ('覆盖常见 Spring MVC、Repository/JPA、MyBatis 与测试源码关联',
                      '覆盖常见 Spring MVC、\nRepository/JPA、**MyBatis** 与测试关联',
                      '覆盖 MyBatis', '覆盖MyBatis等常见访问框架'):
            with self.subTest(claim=claim):
                with self.assertRaisesRegex(ValueError, 'unqualified'):
                    readme.validate_readme(readme.render_readme() + '\n- ' + claim)

    def test_missing_xml_limitation_is_rejected(self):
        text = readme.render_readme().replace(readme.XML_LIMITATION, 'XML 支持情况未说明')
        with self.assertRaisesRegex(ValueError, '纯 XML Mapper'):
            readme.validate_readme(text)

    def test_each_required_support_term_is_mandatory(self):
        for term in ('MyBatis-Plus', 'BaseMapper', 'IService', 'ServiceImpl',
                     '@TableName', '@Select', 'Java 注解 SQL'):
            with self.subTest(term=term):
                text = readme.render_readme().replace(term, 'omitted')
                with self.assertRaisesRegex(ValueError, 'support scope'):
                    readme.validate_readme(text)

    def test_bad_template_fails_before_output_creation(self):
        mirror = self.mirror_sources()
        template_path = mirror / readme.TEMPLATE
        good = template_path.read_text(encoding='utf-8')
        cases = ((good + '\n- 覆盖常见 Spring MVC、MyBatis。\n', b'unqualified'),
                 (good.replace(readme.XML_LIMITATION, 'XML omitted'), '纯 XML Mapper'.encode()),
                 (good + '\n${UNKNOWN_PLACEHOLDER}\n', b'UNKNOWN_PLACEHOLDER'))
        for text, error in cases:
            with self.subTest(error=error):
                template_path.write_text(text, encoding='utf-8')
                target = self.root / 'rejected.md'
                result = self.cli('--output', target, source_root=mirror)
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)
                self.assertFalse(target.exists())

    def test_check_rejects_stale_export_and_never_rewrites_it(self):
        good = readme.render_readme()
        cases = ((good + '\n- 覆盖常见 Spring MVC、MyBatis。\n', b'unqualified'),
                 (good.replace(readme.XML_LIMITATION, 'XML omitted'), '纯 XML Mapper'.encode()),
                 (good + '\nStale scaffold content.\n', b'differs'))
        target = self.root / 'README.md'
        for text, error in cases:
            with self.subTest(error=error):
                target.write_text(text, encoding='utf-8')
                before = (target.read_bytes(), target.stat().st_mtime_ns)
                result = self.cli('--check', target)
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)
                self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)

    def test_output_refuses_existing_files_without_modification(self):
        target = self.root / 'README.md'
        target.write_bytes(b'SENTINEL')
        before = (target.read_bytes(), target.stat().st_mtime_ns)
        result = self.cli('--output', target)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'README export failed:', result.stderr)
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)

    def test_output_refuses_symlink_without_modifying_target(self):
        target = self.root / 'sentinel.md'
        target.write_bytes(b'SENTINEL')
        link = self.root / 'README.md'
        link.symlink_to(target)
        result = self.cli('--output', link)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_bytes(), b'SENTINEL')

    def test_missing_check_target_is_not_created(self):
        target = self.root / 'absent.md'
        result = self.cli('--check', target)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(target.exists())

    def test_no_implicit_write_action(self):
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
