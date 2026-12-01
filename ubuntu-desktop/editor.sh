#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"

bash "$ROOT_DIR/integrations/nvim/install.sh"
bash "$ROOT_DIR/integrations/vscode/install.sh"
