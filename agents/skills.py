#!/usr/bin/env python3
"""Apply skill links separately from upstream updates.

apply (default) never fetches. update stages and validates whole repositories,
then switches a current link. update --daily preserves daily latest tracking;
update --missing only prepares repositories not installed in the new store yet.
Old paths and root-level *.local.toml remain supported during migration.
"""
import argparse
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
import time
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    print("link-skills: python tomllib not available (need 3.11+)", file=sys.stderr)
    sys.exit(1)

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "lib"))
from state import AlreadyRunning, locked, link_atomic

USER_HOME = Path.home()
STORE = USER_HOME / ".local" / "share" / "dotfiles-skills"
GIT_BASE = "https://github.com"
LOCATIONS = {
    "codex": USER_HOME / ".agents" / "skills",
    "claude": USER_HOME / ".claude" / "skills",
    "claude-work": USER_HOME / ".claude-work" / "skills",
}
SECTIONS = {"all": ["codex", "claude"], "codex": ["codex"], "claude": ["claude"],
            "claude-work": ["claude-work"]}
PATH_ROOTS = [ROOT_DIR / "agents" / "skills", ROOT_DIR / "shared" / "skills", ROOT_DIR / "skills.local"]
# 旧 npx 版の記録。明示移行でコピーを退避する際だけ読み、自動では撤去しない。
LEGACY_STATE = USER_HOME / ".agents" / ".dotfiles-managed-skills.json"
LEGACY_LOCATIONS = {"agents": "codex", "claude": "claude", "claude-work": "claude-work"}

NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]*$")
SOURCE_RE = re.compile(r"^([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)(?:/(.+))?$")


def info(msg):
    print(f"link-skills: {msg}")


def warn(msg):
    print(f"link-skills: {msg}", file=sys.stderr)


def die(msg):
    warn(msg)
    sys.exit(1)


def inside(path, root):
    return path == root or root in path.parents


def load_manifests(paths):
    """マニフェストを検証して {name: spec} と {location: set(name)} を返す。"""
    specs, desired, refs = {}, {loc: set() for loc in LOCATIONS}, []
    for path in paths:
        try:
            data = tomllib.loads(path.read_text())
        except tomllib.TOMLDecodeError:
            raise ValueError(f"invalid TOML manifest: {path}") from None
        if set(data) - {"skills", *SECTIONS}:
            die(f"unknown section {sorted(set(data) - {'skills', *SECTIONS})} ({path})")
        entries = data.get("skills", {})
        if not isinstance(entries, dict):
            raise ValueError(f"skills must be a table: {path}")
        for name, entry in entries.items():
            if not NAME_RE.fullmatch(name):
                die(f"invalid skill name [skills.{name}] ({path})")
            if not isinstance(entry, dict) or len(entry) != 1 or set(entry) - {"source", "path"}:
                die(f"[skills.{name}] needs exactly one of source/path ({path})")
            if not all(isinstance(value, str) for value in entry.values()):
                die(f"[skills.{name}] source/path must be a string ({path})")
            if "source" in entry:
                m = SOURCE_RE.match(entry["source"])
                if not m or any(p in ("", ".", "..") for p in (m.group(3) or "x").split("/")):
                    die(f"[skills.{name}] invalid source {entry['source']!r} ({path})")
                specs[name] = {"repo": (m.group(1), m.group(2)), "dir": m.group(3) or ""}
            else:
                target = (ROOT_DIR / entry["path"]).resolve()
                if not any(root in target.parents for root in PATH_ROOTS):
                    die(f"[skills.{name}] path must be under agents/skills, shared/skills or skills.local ({path})")
                specs[name] = {"path": target}
        for section, locs in SECTIONS.items():
            sec = data.get(section, {})
            if not isinstance(sec, dict) or set(sec) - {"skills"} or not isinstance(sec.get("skills", []), list):
                die(f"[{section}] takes only skills = [...] ({path})")
            if not all(isinstance(name, str) for name in sec.get("skills", [])):
                die(f"[{section}].skills must contain strings ({path})")
            refs += [(section, name, locs) for name in sec.get("skills", [])]
    for section, name, locs in refs:
        if name not in specs:
            die(f"skill {name!r} in [{section}] but no [skills.{name}]")
        for loc in locs:
            desired[loc].add(name)
    return specs, desired


def git(*args, cwd=None):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    if proc.returncode:
        raise RuntimeError("git operation failed (credentials and remote diagnostics suppressed)")
    return proc.stdout.strip()


def repo_key(repo):
    return "__".join(repo).lower()


def checkout_dir(repo):
    return STORE / "v2" / repo_key(repo) / "current"


def available_dir(repo):
    current = checkout_dir(repo)
    if current.is_dir():
        return current
    # Existing links remain usable until update + apply have been run once.
    return STORE / repo_key(repo)


def validate_checkout(directory, subdirs):
    root = directory.resolve()
    for subdir in subdirs:
        skill = directory / subdir / "SKILL.md"
        if not skill.is_file() or not inside(skill.resolve(), root):
            raise RuntimeError("repository is missing a declared SKILL.md or points outside its checkout")


def sync_repo(repo, subdirs, missing=False):
    current = checkout_dir(repo)
    if missing and current.is_dir():
        validate_checkout(current, subdirs)
        return
    base = current.parent
    base.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".fetch.", dir=base))
    try:
        checkout = temporary / "repo"
        legacy = STORE / repo_key(repo)
        if missing and legacy.is_dir():
            # A layout migration must not also upgrade an installed skill.
            # Preserve the existing commit; never discard edits in its checkout.
            if git("status", "--porcelain", cwd=legacy):
                raise RuntimeError("legacy checkout has local changes; review before migrating")
            revision = git("rev-parse", "HEAD", cwd=legacy)
            git("clone", "--no-hardlinks", "--no-checkout", str(legacy), str(checkout))
            git("checkout", "--detach", revision, cwd=checkout)
        else:
            git("clone", "--depth", "1", "--no-tags", f"{GIT_BASE}/{'/'.join(repo)}", str(checkout))
        validate_checkout(checkout, subdirs)
        revision = git("rev-parse", "HEAD", cwd=checkout)
        if not re.fullmatch(r"[0-9a-f]{40,64}", revision):
            raise RuntimeError("invalid repository revision")
        release = base / "releases" / revision
        release.parent.mkdir(exist_ok=True)
        if not release.exists():
            checkout.rename(release)
        validate_checkout(release, subdirs)
        if not current.is_symlink() or current.resolve() != release.resolve():
            link_atomic(current, release)
            info(f"updated {'/'.join(repo)} to {revision[:12]}")
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def migrate_legacy(targets):
    """Only on explicit request: back up old copied entries after validation."""
    if not LEGACY_STATE.exists():
        return
    data = json.loads(LEGACY_STATE.read_text())
    managed = data.get("managed")
    if (data.get("version") != 2 or not isinstance(managed, dict)
            or set(managed) - set(LEGACY_LOCATIONS)
            or not all(isinstance(v, list) and all(isinstance(n, str) and NAME_RE.fullmatch(n) for n in v) for v in managed.values())):
        raise RuntimeError("unsupported legacy skills state; inspect it manually")
    backup = state_dir() / "backups" / ("skills-" + datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}")
    for old_loc, names in managed.items():
        loc = LEGACY_LOCATIONS[old_loc]
        for name in names:
            target = targets.get((loc, name))
            if target is None:
                continue  # Unrequested old entries are never swept automatically.
            entry = LOCATIONS[loc] / name
            if (entry.exists() or entry.is_symlink()) and not owned(entry):
                saved = backup / loc / name
                saved.parent.mkdir(parents=True, exist_ok=True)
                entry.rename(saved)
                info(f"backed up legacy entry {loc}/{name}: {saved}")
    # Keep the old file as migration evidence; it does not confer ownership.


def link_target(p):
    """symlink が直接指すパス（相対なら絶対化。最終到達先までは辿らない）。"""
    return Path(os.path.normpath(os.path.join(p.parent, os.readlink(p))))


def owned(p):
    return p.is_symlink() and any(inside(link_target(p), r) for r in [STORE, *PATH_ROOTS])


def place(dest, target):
    """dest -> target の symlink を用意する。手置きの同名 entry があれば False。"""
    if dest.is_symlink() and link_target(dest) == target:
        return True
    if not owned(dest) and (dest.exists() or dest.is_symlink()):
        warn(f"skip {dest}: not managed by dotfiles (remove it to let dotfiles manage)")
        return False
    link_atomic(dest, target)
    info(f"link {dest} -> {target}")
    return True


def state_dir():
    return Path(os.environ.get("XDG_STATE_HOME", USER_HOME / ".local/state")) / "dotfiles"


def apply_links(specs, desired, plan=False, migrate=False):
    targets = {}
    # Validate everything before changing links or migrating legacy copies.
    for loc, names in desired.items():
        for name in sorted(names):
            spec = specs[name]
            if "repo" in spec:
                directory = available_dir(spec["repo"])
                validate_checkout(directory, [spec["dir"]])
                target = directory / spec["dir"]
            else:
                target = spec["path"]
                if not (target / "SKILL.md").is_file():
                    raise RuntimeError(f"{name}: SKILL.md not found; run skills.py update first")
            targets[(loc, name)] = target
    if migrate and not plan:
        migrate_legacy(targets)
    failed = False
    for (loc, name), target in sorted(targets.items()):
        dest = LOCATIONS[loc] / name
        if plan:
            if dest.is_symlink() and link_target(dest) == target:
                continue
            conflict = (dest.exists() or dest.is_symlink()) and not owned(dest)
            info(f"{'CONFLICT' if conflict else 'link'} {loc}/{name}")
            failed |= conflict
        elif not place(dest, target):
            failed = True
    for loc, root in LOCATIONS.items():
        for entry in sorted(root.iterdir()) if root.is_dir() else []:
            if owned(entry) and entry.name not in desired[loc]:
                info(f"unlink {loc}/{entry.name}")
                if not plan:
                    entry.unlink()
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=["apply", "update"], default="apply")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--check", action="store_true", help="validate declarations only, without writes")
    parser.add_argument("--missing", action="store_true", help="update: fetch only missing repositories")
    parser.add_argument("--daily", action="store_true", help="update: run at most once per 24 hours after a successful update")
    parser.add_argument("--migrate-legacy", action="store_true", help="apply: back up old copied skills before linking")
    args = parser.parse_args()
    if (args.missing or args.daily) and args.action != "update":
        parser.error("--missing/--daily require update")
    if args.migrate_legacy and args.action != "apply":
        parser.error("--migrate-legacy requires apply")
    manifests = [args.manifest or ROOT_DIR / "agents/skills.toml"]
    if not args.manifest:
        manifests += [p for p in [ROOT_DIR / "skills.local.toml", ROOT_DIR / "agents/skills.local.toml"] if p.is_file()]
    try:
        specs, desired = load_manifests(manifests)
        if args.check:
            return 0
        def operate():
            if args.action == "apply":
                return apply_links(specs, desired, plan=args.plan, migrate=args.migrate_legacy)
            used = set().union(*desired.values())
            repos = {}
            for name in sorted(used):
                spec = specs[name]
                if "repo" in spec:
                    repos.setdefault(spec["repo"], []).append(spec["dir"])
            stamp = state_dir() / "skills-update.stamp"
            if args.daily and stamp.exists() and time.time() - stamp.stat().st_mtime < 86400:
                return 0
            failed = False
            for repo, subdirs in sorted(repos.items()):
                if args.plan:
                    info(f"update {'/'.join(repo)}")
                    continue
                try:
                    sync_repo(repo, subdirs, missing=args.missing)
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    warn(f"failed {'/'.join(repo)}: {error}; previous version retained")
                    failed = True
            if not failed and not args.plan and not args.missing:
                stamp.touch()
            return int(failed)
        if args.plan:
            return operate()
        with locked(state_dir() / "skills.lock"):
            if args.daily:
                stamp = state_dir() / "skills-update.stamp"
                if stamp.exists() and time.time() - stamp.stat().st_mtime < 86400:
                    return 0
                # Only the lock holder replaces the log. Another shell must
                # not truncate the current updater's diagnostics.
                with (state_dir() / "link-skills.log").open('w') as log, redirect_stdout(log), redirect_stderr(log):
                    try:
                        return operate()
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                        warn(f"failed: {error}")
                        return 1
            return operate()
    except AlreadyRunning as error:
        if args.daily:
            return 0
        warn(str(error))
        return 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        warn(f"failed: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
