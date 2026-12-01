# マシン判定はここにのみ書く。初回の結果を PROFILE_FILE に保存し、以後はそれが正

PROFILE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/machine"

detect_machine() {
  if [ "$(uname)" = "Darwin" ]; then
    echo "mac"
    return
  fi
  # Omarchy(Arch + Hyprland)は os-release の ID で判定する
  if [ -r /etc/os-release ] && (. /etc/os-release && [ "${ID:-}" = "omarchy" ]); then
    echo "omarchy"
    return
  fi
  # Ubuntu の desktop/server は用途の選択なので OS だけから推測しない。
  echo "マシンを自動判定できません。./init.sh <machine> で明示してください(例: server)。" >&2
  return 1
}

resolve_machine() {
  if [ -f "$PROFILE_FILE" ]; then
    cat "$PROFILE_FILE"
  else
    detect_machine
  fi
}

save_machine() {
  mkdir -p "$(dirname "$PROFILE_FILE")"
  echo "$1" >"$PROFILE_FILE"
}
