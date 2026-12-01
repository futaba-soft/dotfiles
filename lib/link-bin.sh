#!/bin/bash
# Compatibility entry point. bins.local still overrides shared command names.
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/link.py" --bin-only "$@"
