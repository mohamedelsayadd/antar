#!/bin/sh
# Installs or upgrades Antar on macOS and Linux, for this user only. Run it again at any time; your data is kept.
#   curl -LsSf https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.sh | sh
set -u

fail() {
  echo "" >&2
  echo "Antar was not installed. This step failed: $1" >&2
  echo "$2 Then run the same line again; that is safe." >&2
  exit 1
}

install_uv() {
  echo "Installing uv, which manages Antar's files..."
  command -v curl >/dev/null || fail "download uv" "Install curl."
  script=$(mktemp) || fail "download uv" "Make sure that your disk is not full."
  curl -LsSf https://astral.sh/uv/install.sh -o "$script" || fail "download uv" "Check your internet connection."
  UV_INSTALL_DIR="$HOME/.local/bin" sh "$script" || fail "install uv" "Read the message above."
  rm -f "$script"
}

# A search ends by itself after at most 33 minutes.
stop_antar() {
  waited=0
  while true; do
    "$1" stop >/dev/null 2>&1 # versions before 0.5 do not know this and answer 2
    [ $? -eq 1 ] || return 0
    [ "$waited" -lt 2100 ] || fail "close the old version" "Antar is searching right now. Wait a few minutes."
    [ "$waited" -gt 0 ] || echo "Antar is searching right now; waiting for it to finish..."
    sleep 15
    waited=$((waited + 15))
  done
}

main() {
  PATH="$PATH:$HOME/.local/bin:$HOME/.cargo/bin"
  export PATH
  command -v uv >/dev/null || install_uv

  bin=$(uv tool dir --bin) || fail "find the folder for programs" "Update uv with: uv self update."
  antar="$bin/antar"
  [ ! -x "$antar" ] || stop_antar "$antar"

  echo "Installing Antar..."
  # ANTAR_INSTALL_SOURCE is only for tests: a wheel to install instead of the released version.
  uv tool install --upgrade "${ANTAR_INSTALL_SOURCE:-antar-agent}" ||
    fail "install Antar" "Check your internet connection and the message above."
  uv tool update-shell >/dev/null 2>&1 || echo "Note: 'antar' works in a terminal only after you add $bin to your PATH."

  echo "Installing the browser that Antar searches with (about 200 MB)..."
  # The input of this script is the script itself, so questions need the terminal.
  if (: </dev/tty) 2>/dev/null; then input=/dev/tty; else input=/dev/null; fi
  "$antar" install-browser <"$input" || fail "install the browser" "Check your internet connection."

  echo "Creating the icon..."
  "$antar" shortcut || echo "Note: Antar works without the icon. Open it with: $antar open"

  echo "Opening Antar..."
  "$antar" open || fail "open Antar" "Read the message above."
  echo "Done. From now on, open Antar with its icon. You can close this window."
}

main # on the last line, so that a download that was cut off does nothing
