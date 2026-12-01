"""Failed replacement must preserve the previous durable record."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from support import module
state = module('dotfiles_state_test', 'lib/state.py')


class StateTest(unittest.TestCase):
    def test_failed_save_preserves_previous_record_and_removes_temporary_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); path = root / 'state.json'; path.write_bytes(b'previous')
            with patch.object(state.os, 'replace', side_effect=OSError('failure')):
                with self.assertRaises(OSError): state.write_json(path, {'new': True})
            self.assertEqual(path.read_bytes(), b'previous')
            self.assertEqual(list(root.iterdir()), [path])

    def test_lock_prevents_two_apply_processes(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'apply.lock'
            program = 'import sys;sys.path.insert(0,sys.argv[1]);from state import locked\nwith locked(sys.argv[2]): print("unexpected")'
            with state.locked(path):
                result = subprocess.run([sys.executable, '-c', program, str(Path(state.__file__).parent), str(path)], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('unexpected', result.stdout)
            with state.locked(path): pass


if __name__ == '__main__': unittest.main()
