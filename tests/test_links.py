"""Final overlays, local overrides and preservation of unmanaged HOME entries."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from support import module
links = module('dotfiles_link_test', 'lib/link.py')
config = module('dotfiles_config_test', 'agents/config.py')


class LinkTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve(); self.root = self.base / 'repo'; self.user = self.base / 'user'; self.user.mkdir()
        self.backup = self.base / 'backup'; self.config = self.user / '.config'
        self.shared = self.root / 'shared/home'; self.profile = self.root / 'mac/home'
        self.shared.mkdir(parents=True); self.profile.mkdir(parents=True)
        p = contextlib.redirect_stdout(io.StringIO()); p.__enter__(); self.addCleanup(p.__exit__, None, None, None)

    def file(self, path, text='value'):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text); return path

    def apply(self, plan=False):
        desired = links.desired_links(self.root, 'mac', self.config)
        links.apply_links(self.root, self.user, desired, self.backup, plan)

    def test_profile_override_is_linked_once_and_second_apply_is_noop(self):
        self.file(self.shared / '.config/tool/config', 'shared')
        source = self.file(self.profile / '.config/tool/config', 'profile')
        self.apply(); target = self.user / '.config/tool/config'
        self.assertEqual(target.readlink(), source)
        before = target.lstat().st_ino
        with patch.object(links, 'link_atomic', wraps=links.link_atomic) as write:
            self.apply(); write.assert_not_called()
        self.assertEqual(target.lstat().st_ino, before)

    def test_profile_file_replaces_shared_subtree(self):
        self.file(self.shared / '.tool/child')
        source = self.file(self.profile / '.tool')
        self.apply(); self.assertEqual((self.user / '.tool').readlink(), source)

    def test_unmanaged_files_are_backed_up_and_local_files_are_preserved(self):
        self.file(self.shared / '.configfile'); self.file(self.profile / '.gitconfig.local', 'repo-local')
        self.file(self.user / '.configfile', 'manual'); self.file(self.user / '.gitconfig.local', 'private')
        self.apply()
        self.assertEqual((self.backup / '.configfile').read_text(), 'manual')
        self.assertEqual((self.user / '.gitconfig.local').read_text(), 'private')
        self.assertFalse((self.user / '.gitconfig.local').is_symlink())

    def test_foreign_parent_symlink_is_refused_before_writes(self):
        external = self.base / 'external'; external.mkdir()
        (self.user / '.config').symlink_to(external, target_is_directory=True)
        self.file(self.shared / '.config/tool'); self.file(self.shared / '.other')
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse((self.user / '.other').exists()); self.assertEqual(list(external.iterdir()), [])

    def test_local_bin_override_wins_without_intermediate_common_link(self):
        self.file(self.shared / '.local/bin/tool', 'shared')
        private = self.file(self.base / 'private-tool', 'private')
        self.file(self.config / 'dotfiles/bins.local', f'tool={private}\n')
        self.apply(); self.assertEqual((self.user / '.local/bin/tool').readlink(), private)
        with patch.object(links, 'link_atomic', wraps=links.link_atomic) as write:
            self.apply(); write.assert_not_called()

    def test_plan_makes_no_directories_or_backups(self):
        self.file(self.shared / '.config/tool')
        self.apply(plan=True)
        self.assertEqual(list(self.user.iterdir()), []); self.assertFalse(self.backup.exists())

    def test_codex_configuration_is_not_symlinked(self):
        self.file(self.profile / '.codex/config.toml', 'legacy')
        self.apply(); self.assertFalse((self.user / '.codex/config.toml').exists())

    def test_detaching_codex_preserves_runtime_and_mcp_settings(self):
        source = self.file(self.root / 'server/home/.codex/config.toml', 'runtime and MCP')
        target = self.user / '.codex/config.toml'; target.parent.mkdir(); target.symlink_to(source)
        with patch.object(config, 'ROOT', self.root), patch.dict(config.os.environ, {'CODEX_HOME': str(target.parent)}):
            config.apply('server')
            self.assertFalse(target.is_symlink()); self.assertEqual(target.read_text(), 'runtime and MCP')
            self.file(self.root / 'agents/codex/server.toml', 'new defaults')
            config.apply('server'); self.assertEqual(target.read_text(), 'runtime and MCP')
        self.assertEqual(source.read_text(), 'runtime and MCP')


if __name__ == '__main__': unittest.main()
