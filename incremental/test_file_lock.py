"""Owned synthetic locks only: no analyzer, corpus program, model or profile."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from incremental.engine import ROOT, exclusive_file_lock


class FileLockTest(unittest.TestCase):
    def test_module_import_does_not_require_posix_fcntl(self):
        code = """import sys,importlib.abc
sys.path.insert(0,sys.argv[1])
class RejectFcntl(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname=='fcntl':raise ModuleNotFoundError('fcntl intentionally unavailable')
sys.meta_path.insert(0,RejectFcntl())
import incremental.engine
assert 'fcntl' not in sys.modules
"""
        subprocess.run([sys.executable, '-I', '-c', code, str(ROOT)], check=True, timeout=10)

    def test_process_exclusion_and_exception_release(self):
        parent = ROOT / '.toolchain/tmp'
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='t83-file-lock-', dir=parent) as temporary:
            directory = Path(temporary).resolve()
            lock, acquired = directory / 'lock', directory / 'acquired'
            code = """import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from incremental.engine import exclusive_file_lock
print('waiting',flush=True)
with exclusive_file_lock(sys.argv[2]):
 Path(sys.argv[3]).write_text('acquired')
"""
            child = None
            try:
                with self.assertRaisesRegex(RuntimeError, 'owned synthetic failure'):
                    with exclusive_file_lock(lock):
                        child = subprocess.Popen([sys.executable, '-I', '-c', code, str(ROOT), str(lock), str(acquired)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        self.assertEqual('waiting\n', child.stdout.readline())
                        with self.assertRaises(subprocess.TimeoutExpired):
                            child.wait(timeout=0.3)
                        self.assertFalse(acquired.exists())
                        raise RuntimeError('owned synthetic failure')
                stdout, stderr = child.communicate(timeout=10)
                self.assertEqual(0, child.returncode, stderr)
                self.assertEqual('acquired', acquired.read_text())
                with exclusive_file_lock(lock):
                    pass
            finally:
                if child is not None and child.poll() is None:
                    child.kill()
                    child.communicate()


if __name__ == '__main__':
    unittest.main()
