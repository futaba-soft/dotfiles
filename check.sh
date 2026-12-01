#!/bin/bash
# 各マシンが規約の必須スクリプトを備えているか検査する
set -u

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

REQUIRED=(init.sh install_packages.sh languages.sh editor.sh)
status=0
found=0

for machine_dir in "$ROOT_DIR"/*/; do
  machine="$(basename "$machine_dir")"
  [ -d "$machine_dir/home" ] || continue
  [ "$machine" = "shared" ] && continue
  found=$((found + 1))

  for f in "${REQUIRED[@]}"; do
    if [ ! -x "$ROOT_DIR/$machine/$f" ]; then
      echo "NG: $machine/$f がないか、実行権限がありません"
      status=1
    fi
  done
done

if [ "$found" -eq 0 ]; then
  echo "NG: マシンディレクトリが 1 つも見つかりません"
  status=1
fi

if [ "$status" -eq 0 ]; then
  echo "OK: すべてのマシン($found 台分)が規約を満たしています"
fi
if ! python3 -c 'import tomllib' >/dev/null 2>&1; then
  echo "NG: 検査には Python 3.11 以上が必要です"
  exit 1
fi
python3 "$ROOT_DIR/tests/check_sources.py" || status=1
python3 "$ROOT_DIR/agents/skills.py" --manifest "$ROOT_DIR/agents/skills.toml" --check || status=1
python3 "$ROOT_DIR/agents/mcp.py" --manifest "$ROOT_DIR/agents/mcp.toml" --check || status=1
case "${1:-}" in
  --test)
    # Integration checks using external application builds are explicitly opt-in.
    python3 -m unittest discover -s "$ROOT_DIR/tests" -p 'test_*.py' || status=1 ;;
  "") ;;
  *) echo "usage: ./check.sh [--test]" >&2; status=1 ;;
esac
exit "$status"
