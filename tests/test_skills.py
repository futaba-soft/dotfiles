"""Use local Git repositories to test staged updates; no upstream network calls."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from support import module
skills = module('dotfiles_skills_test', 'agents/skills.py')


class SkillsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.repo = self.base / 'upstream/owner/repo'; self.repo.mkdir(parents=True)
        self.root = self.base / 'dotfiles'; self.root.mkdir()
        self.locations = {name: self.base / name for name in skills.LOCATIONS}
        for name, value in [('STORE', self.base / 'store'), ('ROOT_DIR', self.root),
                            ('GIT_BASE', (self.base / 'upstream').as_uri()), ('LOCATIONS', self.locations),
                            ('USER_HOME', self.base / 'user'), ('LEGACY_STATE', self.base / 'legacy.json'),
                            ('PATH_ROOTS', [self.root / 'agents/skills', self.root / 'shared/skills', self.root / 'skills.local'])]:
            p = patch.object(skills, name, value); p.start(); self.addCleanup(p.stop)
        p = patch.dict(skills.os.environ, {'XDG_STATE_HOME': str(self.base / 'state')}); p.start(); self.addCleanup(p.stop)
        p = contextlib.redirect_stdout(io.StringIO()); p.__enter__(); self.addCleanup(p.__exit__, None, None, None)
        p = contextlib.redirect_stderr(io.StringIO()); p.__enter__(); self.addCleanup(p.__exit__, None, None, None)
        self.git('init', '--quiet')
        (self.repo / 'skills/demo').mkdir(parents=True)
        (self.repo / 'skills/demo/SKILL.md').write_text('version one')
        (self.repo / 'sibling').write_text('shared resource')
        self.commit()
        self.repo_id = ('owner', 'repo')
        self.specs = {'demo': {'repo': self.repo_id, 'dir': 'skills/demo'}}
        self.desired = {loc: ({'demo'} if loc == 'codex' else set()) for loc in self.locations}

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', *args], cwd=self.repo, stderr=subprocess.PIPE, text=True)

    def commit(self):
        self.git('add', '-A'); self.git('commit', '--quiet', '-m', 'test')

    def update(self):
        skills.sync_repo(self.repo_id, ['skills/demo'])

    def test_apply_never_fetches_and_second_apply_does_not_relink(self):
        self.update()
        with patch.object(skills, 'git', side_effect=AssertionError('apply must not fetch')):
            self.assertEqual(skills.apply_links(self.specs, self.desired), 0)
            target = self.locations['codex'] / 'demo'; before = target.lstat().st_ino
            self.assertEqual(skills.apply_links(self.specs, self.desired), 0)
            self.assertEqual(target.lstat().st_ino, before)
            self.assertEqual((target / 'SKILL.md').read_text(), 'version one')
            self.assertEqual((skills.checkout_dir(self.repo_id) / 'sibling').read_text(), 'shared resource')

    def test_update_switches_validated_release_without_changing_skill_links(self):
        self.update(); skills.apply_links(self.specs, self.desired)
        link = self.locations['codex'] / 'demo'; before = link.lstat().st_ino
        old = skills.checkout_dir(self.repo_id).resolve()
        (self.repo / 'skills/demo/SKILL.md').write_text('version two'); self.commit(); self.update()
        self.assertEqual(link.lstat().st_ino, before)
        self.assertEqual((link / 'SKILL.md').read_text(), 'version two')
        self.assertEqual((old / 'skills/demo/SKILL.md').read_text(), 'version one')

    def test_invalid_release_keeps_current_version(self):
        self.update(); old = skills.checkout_dir(self.repo_id).resolve()
        (self.repo / 'skills/demo/SKILL.md').unlink(); self.commit()
        with self.assertRaises(RuntimeError): self.update()
        self.assertEqual(skills.checkout_dir(self.repo_id).resolve(), old)
        self.assertEqual(list(old.parent.parent.glob('.fetch.*')), [])

    def test_failed_fetch_keeps_current_version(self):
        self.update(); old = skills.checkout_dir(self.repo_id).resolve()
        with patch.object(skills, 'git', side_effect=RuntimeError('offline')):
            with self.assertRaises(RuntimeError): self.update()
        self.assertEqual(skills.checkout_dir(self.repo_id).resolve(), old)

    def test_missing_only_does_not_update_existing_release(self):
        self.update(); old = skills.checkout_dir(self.repo_id).resolve()
        with patch.object(skills, 'git', side_effect=AssertionError('must not fetch')):
            skills.sync_repo(self.repo_id, ['skills/demo'], missing=True)
        self.assertEqual(skills.checkout_dir(self.repo_id).resolve(), old)

    def test_missing_only_migrates_legacy_commit_without_upgrading(self):
        legacy = skills.STORE / skills.repo_key(self.repo_id)
        legacy.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '--quiet', str(self.repo), str(legacy)], check=True)
        (self.repo / 'skills/demo/SKILL.md').write_text('upstream new version'); self.commit()
        with patch.object(skills, 'GIT_BASE', '/upstream-must-not-be-contacted'):
            skills.sync_repo(self.repo_id, ['skills/demo'], missing=True)
        self.assertEqual((skills.checkout_dir(self.repo_id) / 'skills/demo/SKILL.md').read_text(), 'version one')
        self.assertEqual((legacy / 'skills/demo/SKILL.md').read_text(), 'version one')

    def test_legacy_edits_are_not_discarded_during_migration(self):
        legacy = skills.STORE / skills.repo_key(self.repo_id)
        legacy.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '--quiet', str(self.repo), str(legacy)], check=True)
        (legacy / 'skills/demo/SKILL.md').write_text('my local edit')
        with self.assertRaises(RuntimeError):
            skills.sync_repo(self.repo_id, ['skills/demo'], missing=True)
        self.assertEqual((legacy / 'skills/demo/SKILL.md').read_text(), 'my local edit')
        self.assertFalse(skills.checkout_dir(self.repo_id).exists())

    def test_update_does_not_install_or_remove_agent_entries(self):
        self.update()
        self.assertFalse(any(path.exists() for path in self.locations.values()))

    def test_unmanaged_copy_is_preserved_even_with_old_state(self):
        self.update(); target = self.locations['codex'] / 'demo'; target.mkdir(parents=True)
        (target / 'notes').write_text('manual changes')
        skills.LEGACY_STATE.write_text(json.dumps({'version': 2, 'managed': {'agents': ['demo']}}))
        self.assertEqual(skills.apply_links(self.specs, self.desired), 1)
        self.assertEqual((target / 'notes').read_text(), 'manual changes')
        self.assertEqual(skills.apply_links(self.specs, self.desired, migrate=True), 0)
        backups = list((self.base / 'state/dotfiles/backups').rglob('notes'))
        self.assertEqual(len(backups), 1); self.assertEqual(backups[0].read_text(), 'manual changes')

    def test_missing_skill_does_not_remove_existing_entries(self):
        self.update(); skills.apply_links(self.specs, self.desired)
        extra = self.locations['codex'] / 'old'; extra.symlink_to(skills.checkout_dir(self.repo_id) / 'skills/demo')
        specs = {'missing': {'repo': self.repo_id, 'dir': 'missing'}}
        desired = {loc: ({'missing'} if loc == 'codex' else set()) for loc in self.locations}
        with self.assertRaises(RuntimeError): skills.apply_links(specs, desired)
        self.assertTrue(extra.is_symlink())

    def test_plan_does_not_place_skills(self):
        self.update()
        self.assertEqual(skills.apply_links(self.specs, self.desired, plan=True), 0)
        self.assertFalse(any(path.exists() for path in self.locations.values()))

    def test_invalid_empty_tables_are_not_treated_as_an_empty_desired_set(self):
        manifest = self.root / 'invalid.toml'
        for text in ('all=[]\n', 'skills=[]\n', '[all]\nskills=[1]\n'):
            manifest.write_text(text)
            with self.assertRaises((ValueError, SystemExit)):
                skills.load_manifests([manifest])

    def test_daily_stamp_is_written_only_after_success(self):
        manifest = self.root / 'skills.toml'
        manifest.write_text('[skills.demo]\nsource="owner/repo/skills/demo"\n[all]\nskills=["demo"]\n')
        argv = ['skills.py', 'update', '--daily', '--manifest', str(manifest)]
        with patch.object(skills.sys, 'argv', argv), patch.object(skills, 'sync_repo', side_effect=RuntimeError('offline')):
            self.assertEqual(skills.main(), 1)
        stamp = self.base / 'state/dotfiles/skills-update.stamp'
        self.assertFalse(stamp.exists())
        with patch.object(skills.sys, 'argv', argv), patch.object(skills, 'sync_repo') as update:
            self.assertEqual(skills.main(), 0); update.assert_called_once()
            self.assertTrue(stamp.exists())
            update.reset_mock(); self.assertEqual(skills.main(), 0); update.assert_not_called()


if __name__ == '__main__': unittest.main()
