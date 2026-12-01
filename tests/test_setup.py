"""Setup ordering and failure reporting without changing an actual machine."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from support import ROOT


class SetupTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / 'repo'; self.root.mkdir()
        self.log = self.root / 'calls'
        self.env = dict(os.environ, SETUP_LOG=str(self.log))

    def script(self, relative, body):
        p = self.root / relative; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('#!/bin/bash\nset -eu\n' + body); p.chmod(0o755)

    def test_init_rejects_platform_before_saving_profile_or_linking(self):
        shutil.copy2(ROOT / 'init.sh', self.root / 'init.sh')
        (self.root / 'fake/home').mkdir(parents=True)
        self.script('lib/common.sh', 'resolve_machine() { echo fake; }\nsave_machine() { echo saved >> "$SETUP_LOG"; }\n')
        self.script('lib/preflight.sh', 'exit 42\n')
        result = subprocess.run(['bash', str(self.root / 'init.sh')], env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 42); self.assertFalse(self.log.exists())

    def test_setup_reports_skill_failure_but_still_attempts_mcp(self):
        shutil.copy2(ROOT / 'setup.sh', self.root / 'setup.sh')
        self.script('lib/common.sh', 'resolve_machine() { echo server; }\n')
        for name in ['lib/preflight.sh', 'lib/link.sh', 'server/install_packages.sh', 'server/languages.sh', 'server/editor.sh']:
            self.script(name, 'echo "$0" >> "$SETUP_LOG"\n')
        (self.root / 'agents').mkdir()
        for name in ['config.py','skills.py','mcp.py']:
            failure = 'raise SystemExit(9)\n' if name == 'skills.py' else ''
            (self.root / 'agents' / name).write_text('import os\nwith open(os.environ["SETUP_LOG"], "a") as f: f.write(__file__ + "\\n")\n' + failure)
        result = subprocess.run(['bash', str(self.root / 'setup.sh')], env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('agents/mcp.py', self.log.read_text())
        self.assertNotIn('基本セットアップが完了しました', result.stdout)


if __name__ == '__main__': unittest.main()
