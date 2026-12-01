#!/bin/bash
set -eu
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
bash "$ROOT_DIR/integrations/nvim/omarchy.sh"
if command -v code >/dev/null; then
  bash "$ROOT_DIR/integrations/vscode/install.sh"
else
  echo "code が無いため vscode 設定をスキップ"
fi
