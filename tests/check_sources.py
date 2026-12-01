"""Offline checks for maintained source files and compatibility links."""
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
failed = False
paths = list(ROOT.glob('*.sh'))
for directory in ['lib', 'agents', 'integrations', 'mac', 'server', 'omarchy', 'ubuntu-desktop', 'shared', 'tests']:
    paths.extend((ROOT / directory).rglob('*'))
seen = set()
for path in paths:
    if path.is_symlink() and not path.exists():
        print(f'NG: broken compatibility link: {path.relative_to(ROOT)}')
        failed = True
    if not path.is_file() or path.resolve() in seen:
        continue
    seen.add(path.resolve())
    try:
        if path.suffix == '.py':
            compile(path.read_bytes(), str(path), 'exec')
        elif path.suffix == '.sh' or path.parent == ROOT / 'shared/home/.local/bin':
            if subprocess.run(['bash', '-n', str(path)], capture_output=True).returncode:
                raise ValueError('invalid shell syntax')
        elif path.suffix == '.toml' and '.local.' not in path.name:
            tomllib.loads(path.read_text())
    except (SyntaxError, ValueError) as error:
        print(f'NG: {path.relative_to(ROOT)}: {type(error).__name__}')
        failed = True
if not failed:
    print('OK: source syntax and compatibility links')
sys.exit(int(failed))
