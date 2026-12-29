#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <build-completion-marker>" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="${PRISM_FF_SRC:-$SCRIPT_DIR/firefox-source}"
[[ "$SRC_DIR" == /* ]] || SRC_DIR="$PWD/$SRC_DIR"
MARKER="$1"

if [[ -f "$MARKER" ]]; then
  echo "Firefox source build already completed."
  exit 0
fi

cd "$SRC_DIR"
./mach build
touch "$MARKER"
echo "Firefox source build completed."
