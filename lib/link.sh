#!/bin/bash
# Compatibility entry point: compose shared + profile before writing HOME.
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/link.py" "$@"
