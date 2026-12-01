#!/usr/bin/env python3
"""Apply user-scoped MCP declarations without adopting manual registrations.

--plan reads only. --adopt AGENT:user:NAME records explicit ownership and exits;
run again to apply changes. Values and CLI diagnostics are never logged because
local manifests and agent configurations can contain credentials.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / 'lib'))
from state import locked, write_json

NAME_RE = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9._-]*$')
AGENTS = ('codex', 'claude')


def config_path(agent):
    if agent == 'codex':
        return Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')).absolute() / 'config.toml'
    directory = os.environ.get('CLAUDE_CONFIG_DIR')
    return (Path(directory).absolute() if directory else Path.home()) / '.claude.json'


def read_servers(agent):
    path = config_path(agent)
    try:
        text = path.read_text()
    except FileNotFoundError:
        # A dangling configuration symlink is an error, not an empty account.
        if path.is_symlink():
            raise RuntimeError(f'{agent}: configuration link is broken') from None
        return {}
    try:
        data = tomllib.loads(text) if agent == 'codex' else json.loads(text)
        servers = data.get('mcp_servers' if agent == 'codex' else 'mcpServers', {})
        if not isinstance(servers, dict) or not all(isinstance(v, dict) for v in servers.values()):
            raise ValueError('invalid server table')
        return servers
    except (ValueError, AttributeError):
        raise RuntimeError(f'{agent}: cannot read user MCP configuration; leaving it unchanged') from None


def normalized(spec):
    if spec.get('type', 'stdio') != 'stdio' or 'url' in spec:
        return None
    return {'command': spec.get('command'), 'args': spec.get('args') or [], 'env': spec.get('env') or {}}


def load_manifests(paths):
    specs, targets = {}, {agent: set() for agent in AGENTS}
    references = []
    for path in paths:
        data = tomllib.loads(path.read_text())
        if set(data) - {'servers', 'all', *AGENTS}:
            raise ValueError(f'unknown manifest section: {path}')
        servers = data.get('servers', {})
        if not isinstance(servers, dict):
            raise ValueError(f'servers must be a table: {path}')
        for name, spec in servers.items():
            if not NAME_RE.fullmatch(name) or not isinstance(spec, dict):
                raise ValueError(f'invalid server name or definition: {name}')
            if set(spec) - {'command', 'args', 'env'}:
                raise ValueError(f'{name}: only command, args, env are supported')
            command, args, env = spec.get('command'), spec.get('args', []), spec.get('env', {})
            if not isinstance(command, str) or not command or not isinstance(args, list) or not all(isinstance(x, str) for x in args):
                raise ValueError(f'{name}: command must be a string and args a string array')
            if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
                raise ValueError(f'{name}: env must contain string values')
            specs[name] = {'command': command, 'args': args, 'env': env}
        for section in ('all', *AGENTS):
            bucket = data.get(section, {})
            if not isinstance(bucket, dict) or set(bucket) - {'servers'}:
                raise ValueError(f'invalid section: {section}')
            names = bucket.get('servers', [])
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise ValueError(f'{section}.servers must be a string array')
            references.extend((section, name) for name in names)
    for section, name in references:
        if name not in specs:
            raise ValueError(f'undefined server: {name}')
        for agent in AGENTS if section == 'all' else (section,):
            targets[agent].add(name)
    return specs, targets


def load_state(path):
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError('ownership file is a broken symlink') from None
        return set()
    except ValueError:
        raise ValueError('invalid MCP ownership file; inspect it before applying') from None
    if not isinstance(data, dict) or data.get('version') != 2 or not isinstance(data.get('managed'), list):
        raise ValueError('unsupported MCP ownership file; see docs/migration.md')
    result = set()
    for row in data['managed']:
        if (not isinstance(row, list) or len(row) != 4 or not all(isinstance(x, str) for x in row)
                or row[0] not in AGENTS or row[1] != 'user' or not Path(row[2]).is_absolute()
                or not NAME_RE.fullmatch(row[3])):
            raise ValueError('invalid MCP ownership entry')
        result.add(tuple(row))
    return result


def key(agent, name):
    # Include the account's configuration path: alternate accounts must not
    # inherit ownership recorded for the default account.
    return (agent, 'user', str(config_path(agent)), name)


def run_cli(agent, args, payload=None):
    try:
        result = subprocess.run([agent, 'mcp', *args], input=payload, text=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                cwd=Path.home(), timeout=30)
    except subprocess.SubprocessError:
        # TimeoutExpired includes argv, which may contain --env credentials.
        raise RuntimeError(f'{agent}: MCP command did not complete; configuration values suppressed') from None
    except OSError:
        raise RuntimeError(f'{agent}: could not execute MCP CLI') from None
    if result.returncode:
        raise RuntimeError(f'{agent}: MCP command failed (exit {result.returncode}); configuration values suppressed')


def add(agent, name, spec):
    if agent == 'claude':
        run_cli(agent, ['add-json', '--scope', 'user', name, '-'], json.dumps(spec))
    else:
        args = ['add', name]
        for k, v in spec['env'].items():
            args.extend(['--env', f'{k}={v}'])
        run_cli(agent, [*args, '--', spec['command'], *spec['args']])


def remove(agent, name):
    run_cli(agent, ['remove', *(['--scope', 'user'] if agent == 'claude' else []), name])


def replace(agent, name, spec, previous):
    # CLI add can discard additional per-server options (e.g. Codex enabled or
    # timeout). Our manifest only owns stdio command/args/env; never silently
    # erase options it cannot reproduce through the supported CLI interface.
    if previous is not None:
        extra = set(previous) - {'type', 'command', 'args', 'env'}
        if extra or normalized(previous) is None:
            raise RuntimeError(f'{agent}:{name}: extended server options require manual review before updating')
    # Codex add updates in place. Claude add refuses an existing entry; if the
    # second step fails, restore exactly that user-scoped entry through its CLI.
    if agent == 'claude' and previous is not None:
        remove(agent, name)
        if name in read_servers(agent):
            raise RuntimeError(f'{agent}:{name}: removal did not take effect')
        try:
            add(agent, name, spec)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            if name not in read_servers(agent):
                add(agent, name, previous)
            raise
    else:
        add(agent, name, spec)
    if normalized(read_servers(agent).get(name, {})) != spec:
        raise RuntimeError(f'{agent}:{name}: registration could not be verified')


def reconcile(specs, targets, managed, save, plan=False):
    failed = False
    for agent in AGENTS:
        own = {row[3] for row in managed if row[:3] == key(agent, '')[:3]}
        names = targets[agent] | own
        if not names:
            continue
        try:
            actual = read_servers(agent)
        except (RuntimeError, OSError) as error:
            print(f'mcp: {error}', file=sys.stderr)
            failed = True
            continue
        for name in sorted(names):
            identity, previous = key(agent, name), actual.get(name)
            wanted = specs[name] if name in targets[agent] else None
            if previous is not None and identity not in managed:
                current = normalized(previous)
                if current == wanted:
                    difference = 'definition matches'
                elif current is None:
                    difference = 'transport differs'
                else:
                    fields = [field for field in ('command', 'args', 'env') if current.get(field) != wanted.get(field)]
                    difference = 'differs: ' + ', '.join(fields)
                print(f'CONFLICT {agent}:user:{name} ({difference}; review --adopt)', file=sys.stderr)
                failed = True
                continue
            if wanted is not None and previous is not None and normalized(previous) == wanted:
                continue
            action = 'remove' if wanted is None else ('add' if previous is None else 'update')
            print(f'{action} {agent}:user:{name}')
            if plan:
                continue
            try:
                # Do not act on an observation that changed while planning.
                if read_servers(agent).get(name) != previous:
                    raise RuntimeError(f'{agent}:{name}: configuration changed; retry after review')
                if wanted is None and previous is None:
                    managed.discard(identity)
                else:
                    if not shutil.which(agent):
                        raise RuntimeError(f'{agent}: CLI unavailable; ownership retained')
                    if config_path(agent).is_symlink():
                        raise RuntimeError(f'{agent}: configuration is a symlink; migrate it before CLI writes (docs/migration.md)')
                    if wanted is None:
                        remove(agent, name)
                        if name in read_servers(agent):
                            raise RuntimeError(f'{agent}:{name}: removal could not be verified')
                        managed.discard(identity)
                    else:
                        replace(agent, name, wanted, previous)
                        managed.add(identity)
                save(managed)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                print(f'mcp: {error}', file=sys.stderr)
                failed = True
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', nargs='?', type=Path, help='use only this manifest (legacy invocation)')
    parser.add_argument('--manifest', dest='manifest_option', type=Path)
    parser.add_argument('--check', action='store_true', help='validate declarations only')
    parser.add_argument('--plan', action='store_true', help='show actions and conflicts without writing or calling agent CLIs')
    parser.add_argument('--adopt', action='append', default=[], metavar='AGENT:user:NAME', help='explicitly record ownership, then exit without changing registrations')
    parser.add_argument('--state', type=Path, default=Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'dotfiles/mcp.json')
    args = parser.parse_args()
    path = args.manifest_option or args.manifest
    paths = [path] if path else [ROOT_DIR / 'agents/mcp.toml']
    if not path:
        # Keep local overrides in their existing location during migration.
        paths += [p for p in [ROOT_DIR / 'mcp.local.toml', ROOT_DIR / 'agents/mcp.local.toml'] if p.is_file()]
    try:
        specs, targets = load_manifests(paths)
        if args.check:
            return 0
        def operate():
            managed = load_state(args.state)
            def save(value):
                write_json(args.state, {'version': 2, 'managed': sorted(value)})
            if args.adopt:
                additions = set()
                for item in args.adopt:
                    parts = item.split(':')
                    if len(parts) != 3 or parts[0] not in AGENTS or parts[1] != 'user' or not NAME_RE.fullmatch(parts[2]):
                        raise ValueError('use --adopt AGENT:user:NAME')
                    agent, _, name = parts
                    if name not in read_servers(agent):
                        raise ValueError(f'{item}: no user-scoped registration exists')
                    additions.add(key(agent, name))
                    print(f'adopt {item}')
                if not args.plan:
                    save(managed | additions)
                return 0
            return reconcile(specs, targets, managed, save, plan=args.plan)
        if args.plan:
            return operate()
        with locked(args.state.with_suffix('.lock')):
            return operate()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        # TOML decode diagnostics may include values from a private manifest.
        if isinstance(error, tomllib.TOMLDecodeError):
            print('mcp: invalid TOML; inspect the manifest locally', file=sys.stderr)
        else:
            print(f'mcp: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
