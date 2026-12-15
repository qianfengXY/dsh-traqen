"""Synthetic native-attribute simulation, NOT a Windows-machine test."""
import builtins
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'private_cache_native', Path(__file__).resolve().parents[1] / 'private-cache-native.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='private-cache-tree-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.snapshot = self.root / 'build' / 'snapshot'
        (self.snapshot / 'src' / 'nested').mkdir(parents=True)
        (self.snapshot / 'secret.properties').write_text('MUST_NOT_READ')
        (self.snapshot / 'src' / 'A.java').write_text('class A {}')
        self.request = {'path': str(self.root), 'directory': str(self.snapshot)}

    def verify(self, flagged=None, flags=0x400, rejected_acl=None):
        seen, files = [], []
        def attributes(value):
            target = Path(value)
            seen.append(target)
            return flags if target == flagged else 0x10 if target.is_dir() else 0
        def verify_file(value):
            target = Path(value)
            files.append(target)
            if target == rejected_acl:
                raise ValueError('Unowned or nonprivate file')
        # No source/configuration reads. Native ACL checks are simulated here.
        with patch.object(builtins, 'open', side_effect=AssertionError('content read')):
            native.verify_directory_tree(self.request, attributes, verify_file)
        self.assertCountEqual(files, [self.snapshot / 'secret.properties', self.snapshot / 'src' / 'A.java'])
        return seen

    def test_install_attributes_only(self):
        leaf = self.snapshot / 'src' / 'A.java'
        for request in [dict(self.request, action='verify-install-tree'),
                        dict(path=str(self.root), action='verify-install-file', file=str(leaf))]:
            def attributes(target):
                return 0x400 if Path(target) == flagged else 0x10 if Path(target).is_dir() else 0
            flagged = None
            native.verify_install(request, attributes)
            for flagged in (self.root, self.snapshot, leaf):
                with self.assertRaises(native.InstallReparseError):
                    native.verify_install(request, attributes)

    def test_inventory_includes_ancestor_chain_and_all_nested_entries(self):
        seen = self.verify()
        for target in [self.root, self.root / 'build', self.snapshot,
                       self.snapshot / 'src' / 'nested', self.snapshot / 'secret.properties',
                       self.snapshot / 'src' / 'A.java']:
            self.assertIn(target, seen)

    def test_native_nonredirecting_directory_reparse_rejected(self):
        for target in [self.root, self.root / 'build', self.snapshot,
                       self.snapshot / 'src' / 'nested']:
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.verify(target, 0x410)

    def test_native_inventory_has_a_fixed_entry_budget(self):
        with patch.object(native, 'MAX_TREE_ENTRIES', 2), self.assertRaises(native.TreeBudgetError):
            self.verify()

    def test_every_leaf_acl_is_verified_and_rejection_propagates(self):
        for target in [self.snapshot / 'secret.properties', self.snapshot / 'src' / 'A.java']:
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.verify(rejected_acl=target)

    def test_native_file_reparse_and_missing_entry_rejected(self):
        for flags in [0x400, 0xffffffff]:
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                self.verify(self.snapshot / 'secret.properties', flags)

    def test_boundary_escape_rejected_before_inventory(self):
        self.request['directory'] = str(self.root.parent / 'outside')
        with self.assertRaises(ValueError):
            self.verify()

    def test_parent_component_rejected(self):
        self.request['directory'] = str(self.snapshot / '..' / 'snapshot')
        with self.assertRaises(ValueError):
            self.verify()

    def test_nondirectory_ancestor_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(self.root / 'build', 0)


if __name__ == '__main__':
    unittest.main()
