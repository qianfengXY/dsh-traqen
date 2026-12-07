"""Windows filename semantics are simulated; no Windows or project analysis is claimed."""
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import snapshot


class WindowsSnapshotTests(unittest.TestCase):
    def test_windows_reserved_and_escaping_names_fail_closed(self):
        for name in ('../src/main/java/A.java', 'C:/src/main/java/A.java', 'src/main/java/..\\A.java',
                     'src/main/java/CON.java', 'src/main/java/aux.txt.java', 'src/main/java/A.java.',
                     'src/main/java/A .java ', 'src/main/java/COM1.java', 'src/main/java/a:b.java'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                snapshot.archive_parts(name, windows=True)
        self.assertEqual(snapshot.archive_parts('src/main/java/示例 A.java', windows=True)[-1], '示例 A.java')

    def test_windows_case_collision_is_rejected_without_overwriting_the_first_file(self):
        self.run_archive([('src/main/java/A.java', b'class A {}\r\n'),
                          ('src/main/java/a.java', b'class Another {}\n')], failure='collision')

    def test_crlf_bytes_and_git_posix_paths_survive_windows_simulation(self):
        self.run_archive([('src/main/java/A.java', b'class A {}\r\n'),
                          ('src/test/java/ATest.java', b'class ATest {}\r\n')])

    def run_archive(self, entries, failure=None):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w') as archive:
            for name, body in entries:
                member = tarfile.TarInfo(name)
                member.size = len(body)
                archive.addfile(member, io.BytesIO(body))
        class Process:
            stdout = io.BytesIO(data.getvalue())
            def wait(self, **kwargs): return 0
            def poll(self): return 0
            def kill(self): raise AssertionError('already finished')
        with tempfile.TemporaryDirectory(prefix='t81-snapshot-') as temporary:
            out = Path(temporary).resolve()
            try:
                with patch.object(snapshot.subprocess, 'Popen', return_value=Process()):
                    if failure:
                        with self.assertRaisesRegex(ValueError, failure):
                            snapshot.extract(['git'], {}, 'a' * 40, [], out, windows=True)
                    else:
                        snapshot.extract(['git'], {}, 'a' * 40, [], out, windows=True)
                self.assertEqual((out / entries[0][0]).read_bytes(), entries[0][1])
                if not failure:
                    self.assertEqual((out / entries[1][0]).read_bytes(), entries[1][1])
            finally:
                for file in out.rglob('*.java'):
                    file.chmod(0o600)


if __name__ == '__main__':
    unittest.main()
