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

# The code of the new version does this, because old versions cannot stop a job that waits or hangs.
stop_antar() {
  echo "Closing the installed version..."
  uv tool run --isolated --refresh-package antar-agent --from "$source" antar stop --for-update </dev/null
  code=$?
  [ $code -ne 130 ] || exit 130 # Ctrl+C
  [ $code -eq 0 ] || fail "close the installed version" "Read the message above."
}

main() {
  PATH="$PATH:$HOME/.local/bin:$HOME/.cargo/bin"
  export PATH
  command -v uv >/dev/null || install_uv

  bin=$(uv tool dir --bin) || fail "find the folder for programs" "Update uv with: uv self update."
  antar="$bin/antar"
  # ANTAR_INSTALL_SOURCE is only for tests: a wheel to install instead of the released version.
  source="${ANTAR_INSTALL_SOURCE:-antar-agent}"
  [ ! -x "$antar" ] || stop_antar

  echo "Installing Antar..."
  uv tool install --upgrade --refresh-package antar-agent "$source" ||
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
