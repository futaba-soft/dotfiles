#!/bin/bash
# Read-only platform check, used before saving a profile or creating links.
set -eu
machine="${1:?usage: preflight.sh <machine>}"
system="$(uname -s)"
if [ "$machine" = mac ]; then
  [ "$system" = Darwin ] || { echo 'mac profile requires macOS' >&2; exit 1; }
else
  [ "$system" = Linux ] || { echo "$machine profile requires Linux" >&2; exit 1; }
  [ -r /etc/os-release ] || { echo '/etc/os-release is unavailable' >&2; exit 1; }
  . /etc/os-release
  case "$machine" in
    server)
      [ "${ID:-}" = ubuntu ] && [ "${VERSION_ID:-}" = 24.04 ] && [ "$(uname -m)" = x86_64 ] || {
        echo 'server profile requires Ubuntu 24.04 x86_64' >&2; exit 1;
      }
      if grep -qiE 'microsoft|wsl' /proc/version; then
        echo 'server profile does not support WSL' >&2; exit 1
      fi ;;
    ubuntu-desktop)
      [ "${ID:-}" = ubuntu ] || { echo 'ubuntu-desktop profile requires Ubuntu' >&2; exit 1; } ;;
    omarchy)
      [ "${ID:-}" = omarchy ] || { echo 'omarchy profile requires Omarchy' >&2; exit 1; } ;;
    *) echo "unknown profile: $machine" >&2; exit 1 ;;
  esac
fi
command -v python3 >/dev/null || {
  echo 'python3 is required before linking settings (Ubuntu: sudo apt install python3; Mac: install Command Line Tools).' >&2
  exit 1
}
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || {
  echo 'HOME の設定配置には Python 3.9 以上が必要です' >&2
  exit 1
}
