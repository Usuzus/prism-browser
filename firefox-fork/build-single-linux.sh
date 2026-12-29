#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <PrizmBrowser directory> <version> <output file>" >&2
  exit 2
fi

BUNDLE_DIR="$(cd "$1" && pwd)"
VERSION="$2"
OUT_FILE="$3"
[[ "$OUT_FILE" == /* ]] || OUT_FILE="$PWD/$OUT_FILE"
OUT_DIR="$(dirname "$OUT_FILE")"

if [[ ! "$VERSION" =~ ^[0-9]+(\.[0-9]+){1,2}$ ]]; then
  echo "Invalid version '$VERSION'; expected numeric x.y or x.y.z" >&2
  exit 2
fi
if [[ ! -x "$BUNDLE_DIR/launch-prizm.sh" ]] ||
   [[ ! -x "$BUNDLE_DIR/firefox" && ! -x "$BUNDLE_DIR/prism" && ! -x "$BUNDLE_DIR/prizm" ]]; then
  echo "Firefox bundle is missing its browser executable or launch-prizm.sh: $BUNDLE_DIR" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
ARCHIVE="$(mktemp)"
trap 'rm -f "$ARCHIVE"' EXIT
tar -czf "$ARCHIVE" -C "$(dirname "$BUNDLE_DIR")" "$(basename "$BUNDLE_DIR")"
BUNDLE_ID="$(sha256sum "$ARCHIVE" | cut -c1-16)"

cat > "$OUT_FILE" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
VERSION="__PRIZM_VERSION__"
BUNDLE_ID="__PRIZM_BUNDLE_ID__"
OFFSET=000000000000

SELF="$(readlink -f "$0")"
PAYLOAD_START=$((10#$OFFSET + 1))
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_ROOT="$DATA_HOME/abdelrahman-homelabs/prizm-browser/$VERSION-$BUNDLE_ID"
BROWSER_DIR="$APP_ROOT/PrizmBrowser"

if [[ ! -x "$BROWSER_DIR/firefox" ]]; then
  mkdir -p "$APP_ROOT"
  STAGING="$(mktemp -d "$APP_ROOT/.extract.XXXXXX")"
  trap 'rm -rf "$STAGING"' EXIT
  tail -c "+$PAYLOAD_START" "$SELF" | tar -xz -C "$STAGING"
  if [[ -e "$BROWSER_DIR" ]]; then
    echo "Incomplete Prizm installation at $BROWSER_DIR; remove it and retry." >&2
    exit 1
  fi
  mv "$STAGING/PrizmBrowser" "$BROWSER_DIR"
  rmdir "$STAGING"
  trap - EXIT
fi

exec "$BROWSER_DIR/launch-prizm.sh" "$@"
STUB

python3 - "$OUT_FILE" "$VERSION" "$BUNDLE_ID" <<'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
data = path.read_bytes()
data = data.replace(b"__PRIZM_VERSION__", sys.argv[2].encode("ascii"), 1)
data = data.replace(b"__PRIZM_BUNDLE_ID__", sys.argv[3].encode("ascii"), 1)
path.write_bytes(data)
PY

OFFSET="$(wc -c < "$OUT_FILE" | tr -d '[:space:]')"
if (( OFFSET > 999999999999 )); then
  echo "Launcher stub is too large for the embedded payload offset." >&2
  exit 1
fi
OFFSET="$(printf '%012d' "$OFFSET")"
python3 - "$OUT_FILE" "$OFFSET" <<'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
data = path.read_bytes()
placeholder = b"OFFSET=000000000000"
if data.count(placeholder) != 1:
    raise SystemExit("Could not locate the payload offset placeholder")
path.write_bytes(data.replace(placeholder, f"OFFSET={sys.argv[2]}".encode("ascii"), 1))
PY

cat "$ARCHIVE" >> "$OUT_FILE"
chmod +x "$OUT_FILE"
