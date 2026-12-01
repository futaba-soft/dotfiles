#!/usr/bin/env python3
"""Compute the final HOME mapping before changing links. No orphan sweeping."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import sys

from state import link_atomic, locked

ROOT = Path(__file__).resolve().parent.parent


def inside(path, root):
    return path == root or root in path.parents


def link_target(path):
    return Path(os.path.abspath(path.parent / os.readlink(path)))


def owned(path, root):
    return path.is_symlink() and inside(link_target(path), root)


def layer_files(layer):
    result = {}
    def walk(path, relative):
        if path.is_dir() and not path.is_symlink():
            result[relative] = (path, True)
            for child in sorted(path.iterdir()):
                walk(child, relative / child.name)
        else:
            result[relative] = (path, False)
    if layer.is_dir():
        for path in sorted(layer.iterdir()):
            if path.name.startswith('.'):
                walk(path, Path(path.name))
    return result


def desired_links(root, machine, config_dir, bins_only=False):
    desired = {} if bins_only else layer_files(root / 'shared/home')
    if not bins_only:
        overlay = layer_files(root / machine / 'home')
        for relative, entry in overlay.items():
            if not entry[1]:
                # A profile leaf replaces an entire shared subtree.
                desired = {p: v for p, v in desired.items() if relative not in p.parents}
            elif relative in desired and not desired[relative][1]:
                del desired[relative]
            desired[relative] = entry
        # Agent CLIs write this file. config.py seeds/detaches it, never links it.
        desired.pop(Path('.codex/config.toml'), None)
    else:
        for path in sorted((root / 'shared/home/.local/bin').iterdir()):
            if path.is_file():
                desired[Path('.local/bin') / path.name] = (path, False)
    local_bins = config_dir / 'dotfiles/bins.local'
    if local_bins.is_file():
        for line in local_bins.read_text().splitlines():
            if not line or line.startswith('#'):
                continue
            name, sep, source = line.partition('=')
            if not sep or not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*', name) or '..' in name:
                raise ValueError('invalid entry in bins.local (expected name=path)')
            source = Path(source).expanduser().absolute()
            if not source.exists():
                raise ValueError(f'local command is missing: {name}')
            desired[Path('.local/bin') / name] = (source, False)
    return desired


def apply_links(root, user_home, desired, backup, plan=False):
    def stash(path):
        saved = backup / path.relative_to(user_home)
        if saved.exists() or saved.is_symlink():
            raise RuntimeError(f'backup already exists: {saved}')
        saved.parent.mkdir(parents=True, exist_ok=True)
        path.rename(saved)
        print(f'backup: {path} -> {saved}')

    def ensure_dir(path):
        if path == user_home:
            return
        ensure_dir(path.parent)
        if path.is_symlink():
            if not owned(path, root):
                raise RuntimeError(f'refusing unmanaged directory symlink: {path}')
            path.unlink()
        elif path.exists() and not path.is_dir():
            stash(path)
        path.mkdir(exist_ok=True)

    # Refuse foreign directory links before making any changes, including when
    # they appear above a desired file. Never write through them into another tree.
    for relative, (_, is_dir) in desired.items():
        path = user_home / relative
        for parent in ([path] if is_dir else []) + list(path.parents):
            if parent == user_home:
                break
            if parent.is_symlink() and not owned(parent, root):
                raise RuntimeError(f'refusing unmanaged directory symlink: {parent}')
    for relative, (source, is_dir) in sorted(desired.items(), key=lambda item: (len(item[0].parts), str(item[0]))):
        target = user_home / relative
        if is_dir:
            if not plan:
                ensure_dir(target)
            continue
        if target.is_symlink() and link_target(target) == source:
            continue
        if target.exists() and not target.is_symlink() and target.name.endswith('.local'):
            print(f'keep local file: {target}')
            continue
        print(f'link: {target} -> {source}')
        if plan:
            continue
        ensure_dir(target.parent)
        if (target.exists() or target.is_symlink()) and not owned(target, root):
            stash(target)
        link_atomic(target, source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('machine', nargs='?')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--bin-only', action='store_true')
    args = parser.parse_args()
    try:
        if not args.bin_only and (args.machine not in ('mac', 'ubuntu-desktop', 'omarchy', 'server') or not (ROOT / args.machine / 'home').is_dir()):
            raise ValueError('specify mac, ubuntu-desktop, omarchy or server')
        user_home = Path.home()
        state = Path(os.environ.get('XDG_STATE_HOME', user_home / '.local/state')) / 'dotfiles'
        desired = desired_links(ROOT, args.machine, Path(os.environ.get('XDG_CONFIG_HOME', user_home / '.config')), args.bin_only)
        backup = state / 'backups' / (datetime.now().strftime('%Y%m%d-%H%M%S') + f'-{os.getpid()}')
        if args.plan:
            apply_links(ROOT, user_home, desired, backup, plan=True)
        else:
            with locked(state / 'home-links.lock'):
                apply_links(ROOT, user_home, desired, backup)
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f'link: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
