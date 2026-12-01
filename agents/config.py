#!/usr/bin/env python3
"""Seed writable agent configuration; detach only existing dotfiles symlinks."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'lib'))
from state import locked, write_atomic


def apply(machine, plan=False):
    target = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'config.toml'
    template = ROOT / 'agents/codex' / f'{machine}.toml'
    if target.is_symlink():
        source = target.resolve()
        if ROOT not in source.parents or not source.is_file():
            raise RuntimeError('Codex config is an unmanaged or broken symlink; inspect it before migration')
        data = target.read_bytes()  # Preserve registrations, trust choices and edits.
        print('codex config: detach dotfiles symlink, preserving current contents')
    elif target.exists():
        return
    elif template.is_file():
        data = template.read_bytes()
        print(f'codex config: seed from agents/codex/{machine}.toml')
    else:
        return
    if not plan:
        write_atomic(target, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('machine', choices=['mac', 'ubuntu-desktop', 'omarchy', 'server'])
    parser.add_argument('--plan', action='store_true')
    args = parser.parse_args()
    try:
        if args.plan:
            apply(args.machine, True)
        else:
            # Same lock as MCP: detachment must not race CLI configuration writes.
            state = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'dotfiles'
            with locked(state / 'mcp.lock'):
                apply(args.machine)
    except (OSError, RuntimeError) as error:
        print(f'agent config: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
