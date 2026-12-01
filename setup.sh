#!/bin/bash
# 基本セットアップ。private CLI の導入は SSH 設定後に別途行う。
set -eu

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
# 非ログインシェルでも各 CLI を解決できるように PATH を通す。
# - ~/.local/bin: dcx / devcontainer / fd / bat 等
# - ~/.local/share/mise/shims: mise 管理の node/npm/npx 等（後段の MCP 配線などで使う）
# 両ディレクトリは存在しなくても無害（他マシンでは片方だけ or どちらも無い）。
export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"
# shellcheck source=lib/common.sh
source "$ROOT_DIR/lib/common.sh"

MACHINE="$(resolve_machine)"
"$ROOT_DIR/lib/preflight.sh" "$MACHINE"
echo "マシンプロファイル: $MACHINE"

for step in install_packages languages editor; do
  "$ROOT_DIR/$MACHINE/$step.sh"
done

# Agent manifests use tomllib. Check after package installation, before applying.
python3 -c 'import tomllib' || { echo "agent 設定には Python 3.11 以上が必要です" >&2; exit 1; }
status=0
"$ROOT_DIR/lib/link.sh" "$MACHINE" || status=1
python3 "$ROOT_DIR/agents/config.py" "$MACHINE" || status=1
# Initial setup downloads missing repositories; existing versions are not updated.
python3 "$ROOT_DIR/agents/skills.py" update --missing || status=1
python3 "$ROOT_DIR/agents/skills.py" apply || status=1
python3 "$ROOT_DIR/agents/mcp.py" || status=1
if [ "$status" -ne 0 ]; then
  echo "基本セットアップに失敗した項目があります。上のログを確認して再実行してください。" >&2
  exit "$status"
fi
echo "基本セットアップが完了しました。Legacy CLI は bootstrap の SSH 設定後に ./integrations/legacy/install.sh で導入できます。"
