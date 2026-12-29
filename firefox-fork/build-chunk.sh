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
set +e
timeout --signal=INT --kill-after=60s 40m ./mach build
BUILD_STATUS=$?
set -e

if [[ "$BUILD_STATUS" -eq 0 ]]; then
  touch "$MARKER"
  echo "Firefox source build completed."
elif [[ "$BUILD_STATUS" -eq 124 ]]; then
  echo "Build time slice ended; the next step will resume the incremental build."
else
  echo "Firefox source build failed with exit code $BUILD_STATUS." >&2
  exit "$BUILD_STATUS"
fi
