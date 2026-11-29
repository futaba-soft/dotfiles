#!/usr/bin/env bash
# agy は起動時に自分の AppArmor 属性を調べて Terminal Sandbox の可否を判定する。
set -euo pipefail

binary="$(realpath -e -- "$(mise which -C "$HOME" agy)")"
[[ "$binary" =~ ^/[a-zA-Z0-9._/-]+/antigravity$ ]] || {
  echo "unexpected agy executable path: $binary" >&2
  exit 1
}
sudo tee /etc/apparmor.d/agy >/dev/null <<EOF
abi <abi/4.0>,
include <tunables/global>

profile agy "$binary" flags=(unconfined) {
  userns,
  include if exists <local/agy>
}
EOF
sudo apparmor_parser -r /etc/apparmor.d/agy
