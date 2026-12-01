#!/bin/bash
set -eu
exec bash "$(cd "$(dirname "$0")/.." && pwd)/integrations/nvim/server.sh" "$@"
