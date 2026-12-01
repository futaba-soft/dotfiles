"""Ownership, scope and failure regressions. No real accounts or MCP processes."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from support import module
mcp = module('dotfiles_mcp_test', 'agents/mcp.py')
SPEC = {'command': 'new-command', 'args': ['arg'], 'env': {'SETTING': 'value'}}


class MCPTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.actual = {'codex': {}, 'claude': {}}
        self.operations = []
        self.saved = []
        for name, value in (
            ('config_path', lambda agent: self.root / agent / 'config'),
            ('read_servers', lambda agent: deepcopy(self.actual[agent])),
            ('add', self.add), ('remove', self.remove),
        ):
            p = patch.object(mcp, name, value); p.start(); self.addCleanup(p.stop)
        p = patch.object(mcp.shutil, 'which', return_value='/fake/cli'); p.start(); self.addCleanup(p.stop)
        p = contextlib.redirect_stdout(io.StringIO()); p.__enter__(); self.addCleanup(p.__exit__, None, None, None)
        p = contextlib.redirect_stderr(io.StringIO()); p.__enter__(); self.addCleanup(p.__exit__, None, None, None)

    def add(self, agent, name, spec):
        self.operations.append(('add', agent, name))
        self.actual[agent][name] = deepcopy(spec)

    def remove(self, agent, name):
        self.operations.append(('remove', agent, name))
        self.actual[agent].pop(name, None)

    def apply(self, owned=None, codex=('demo',), claude=(), plan=False):
        self.owned = set(owned or ())
        return mcp.reconcile({'demo': SPEC}, {'codex': set(codex), 'claude': set(claude)},
                             self.owned, lambda state: self.saved.append(set(state)), plan)

    def test_changes_existing_owned_definition_and_second_apply_does_nothing(self):
        self.actual['codex']['demo'] = dict(SPEC, command='old')
        identity = mcp.key('codex', 'demo')
        self.assertEqual(self.apply([identity]), 0)
        self.assertEqual(self.actual['codex']['demo'], SPEC)
        self.operations.clear()
        self.assertEqual(self.apply([identity]), 0)
        self.assertEqual(self.operations, [])

    def test_same_name_in_other_agent_does_not_grant_ownership(self):
        self.actual['claude']['demo'] = dict(SPEC, command='manual')
        self.assertEqual(self.apply(), 0)
        self.assertEqual(self.actual['claude']['demo']['command'], 'manual')
        self.assertNotIn(mcp.key('claude', 'demo'), self.owned)

    def test_even_identical_manual_registration_is_a_conflict(self):
        self.actual['codex']['demo'] = deepcopy(SPEC)
        self.assertEqual(self.apply(), 1)
        self.assertFalse(self.owned)
        self.assertEqual(self.operations, [])

    def test_failed_creation_is_not_recorded(self):
        with patch.object(mcp, 'add', side_effect=RuntimeError('failed')):
            self.assertEqual(self.apply(), 1)
        self.assertFalse(self.owned)
        self.assertFalse(self.saved)

    def test_update_does_not_erase_extended_server_options(self):
        old = dict(SPEC, command='old', enabled=False, startup_timeout_sec=7)
        self.actual['codex']['demo'] = deepcopy(old)
        self.assertEqual(self.apply([mcp.key('codex', 'demo')]), 1)
        self.assertEqual(self.actual['codex']['demo'], old)
        self.assertEqual(self.operations, [])

    def test_failed_delete_retains_ownership(self):
        self.actual['codex']['demo'] = deepcopy(SPEC)
        identity = mcp.key('codex', 'demo')
        with patch.object(mcp, 'remove', side_effect=RuntimeError('failed')):
            self.assertEqual(self.apply([identity], codex=()), 1)
        self.assertIn(identity, self.owned)
        self.assertIn('demo', self.actual['codex'])

    def test_missing_cli_retains_ownership(self):
        self.actual['codex']['demo'] = deepcopy(SPEC)
        identity = mcp.key('codex', 'demo')
        with patch.object(mcp.shutil, 'which', return_value=None):
            self.assertEqual(self.apply([identity], codex=()), 1)
        self.assertIn(identity, self.owned)

    def test_read_failure_does_not_become_an_empty_configuration(self):
        identity = mcp.key('codex', 'demo')
        with patch.object(mcp, 'read_servers', side_effect=RuntimeError('unreadable')):
            self.assertEqual(self.apply([identity]), 1)
        self.assertEqual(self.owned, {identity})
        self.assertFalse(self.saved)
        self.assertFalse(self.operations)

    def test_successful_deletion_releases_ownership(self):
        self.actual['codex']['demo'] = deepcopy(SPEC)
        self.assertEqual(self.apply([mcp.key('codex', 'demo')], codex=()), 0)
        self.assertFalse(self.owned)
        self.assertEqual(self.actual['codex'], {})

    def test_alternate_account_does_not_inherit_ownership(self):
        identity = ('codex', 'user', '/different/account/config', 'demo')
        self.actual['codex']['demo'] = deepcopy(SPEC)
        self.assertEqual(self.apply([identity]), 1)
        self.assertEqual(self.owned, {identity})

    def test_claude_failed_update_restores_previous_registration(self):
        old = dict(SPEC, command='old', type='stdio')
        self.actual['claude']['demo'] = old
        identity = mcp.key('claude', 'demo')
        def fail_new(agent, name, spec):
            if spec == SPEC:
                raise RuntimeError('new command rejected')
            self.add(agent, name, spec)
        with patch.object(mcp, 'add', fail_new):
            self.assertEqual(self.apply([identity], codex=(), claude=('demo',)), 1)
        self.assertEqual(self.actual['claude']['demo'], old)
        self.assertIn(identity, self.owned)

    def test_plan_does_not_write_or_call_cli(self):
        self.assertEqual(self.apply(plan=True), 0)
        self.assertFalse(self.operations)
        self.assertFalse(self.saved)
        self.assertFalse(self.owned)

    def test_concurrent_edit_stops_before_overwriting(self):
        with patch.object(mcp, 'read_servers', side_effect=[{}, {'demo': dict(SPEC, command='manual')} ]):
            self.assertEqual(self.apply(), 1)
        self.assertFalse(self.operations)

    def test_cli_writes_are_refused_through_config_symlinks(self):
        target = self.root / 'source'; target.write_text('keep')
        config = mcp.config_path('codex'); config.parent.mkdir(); config.symlink_to(target)
        self.assertEqual(self.apply(), 1)
        self.assertFalse(self.operations)
        self.assertEqual(target.read_text(), 'keep')


class MCPFilesTest(unittest.TestCase):
    def test_timeout_does_not_expose_environment_values(self):
        secret = 'test-only-sensitive-value'
        args = ['add', 'demo', '--env', 'TOKEN=' + secret, '--', 'command']
        error = mcp.subprocess.TimeoutExpired(['codex', 'mcp', *args], 30)
        with patch.object(mcp.subprocess, 'run', side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                mcp.run_cli('codex', args)
        self.assertNotIn(secret, str(caught.exception))

    def test_broken_or_legacy_state_is_not_silently_reset(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'state'
            for data in ('{', '{"managed": ["demo"]}', '{"version":2,"managed":[["other","user","/x","demo"]]}'):
                p.write_text(data)
                with self.assertRaises(ValueError): mcp.load_state(p)
            p.unlink()
            self.assertEqual(mcp.load_state(p), set())

    def test_read_only_user_scope_ignores_project_registration(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'config.json'
            p.write_text(json.dumps({'mcpServers': {'user-server': SPEC}, 'projects': {'/project': {'mcpServers': {'project-server': SPEC}}}}))
            with patch.object(mcp, 'config_path', return_value=p):
                self.assertEqual(set(mcp.read_servers('claude')), {'user-server'})
                p.write_text('{')
                with self.assertRaises(RuntimeError): mcp.read_servers('claude')

    def test_explicit_adoption_records_scope_without_changing_configuration(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); manifest = root / 'mcp.toml'; manifest.write_text('')
            state = root / 'state.json'; config = root / 'config.toml'
            config.write_text('[mcp_servers.demo]\ncommand="manual"\n')
            before = config.read_bytes()
            args = ['mcp.py', '--manifest', str(manifest), '--state', str(state), '--adopt', 'codex:user:demo']
            with patch.object(mcp.sys, 'argv', args), patch.object(mcp, 'config_path', return_value=config):
                self.assertEqual(mcp.main(), 0)
            self.assertEqual(config.read_bytes(), before)
            self.assertEqual(json.loads(state.read_text())['managed'], [['codex', 'user', str(config), 'demo']])


if __name__ == '__main__': unittest.main()
