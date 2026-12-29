#!/usr/bin/env bash
# Zero-compile standalone Prizm Browser packager for low-spec laptops.
# Repackages a prebuilt Mozilla Firefox (Gecko) archive with Prizm policies,
# UI theme (userChrome.css), privacy defaults, and the Prizm Shield WebExtension.
#
# The default download is Firefox ESR. ESR can load the bundled unsigned
# development XPI; stock Release/Beta Firefox requires an AMO-signed XPI.
#
# Usage:
#   ./package-prebuilt.sh --download
#   ./package-prebuilt.sh --download --channel release --xpi /path/signed.xpi
#   ./package-prebuilt.sh /path/to/firefox-*.tar.xz
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OUT_DIR="$SCRIPT_DIR/dist/PrizmBrowser"
CHANNEL="${PRISM_FIREFOX_CHANNEL:-esr}"
XPI_PATH="${PRISM_XPI:-$REPO_ROOT/prism/firefox/prism-shield.xpi}"
DOWNLOAD=0
ARCHIVE=""
TMP_ARCHIVE=""

usage() {
  cat <<EOF
Usage:
  $0 --download [--channel esr|release] [--xpi /path/to/signed.xpi]
  $0 /path/to/firefox-*.tar.xz [--channel esr|release] [--xpi /path/to/signed.xpi]

Channels:
  esr       Firefox ESR; the bundled unsigned development XPI is supported (default).
  release   Stock Release/Beta; requires an AMO-signed XPI.
EOF
}

cleanup() {
  if [[ -n "$TMP_ARCHIVE" && -f "$TMP_ARCHIVE" ]]; then
    rm -f "$TMP_ARCHIVE"
  fi
}
trap cleanup EXIT

xpi_has_signature() {
  python3 - "$1" <<'PY'
import sys
import zipfile

try:
    with zipfile.ZipFile(sys.argv[1]) as archive:
        names = [name.upper() for name in archive.namelist()]
    signed = any(
        name.startswith("META-INF/") and name.endswith((".RSA", ".DSA", ".EC"))
        for name in names
    )
except (OSError, zipfile.BadZipFile):
    signed = False
sys.exit(0 if signed else 1)
PY
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --download)
      DOWNLOAD=1
      shift
      ;;
    --channel)
      if [[ $# -lt 2 ]]; then
        echo "--channel requires esr or release" >&2
        exit 2
      fi
      CHANNEL="$2"
      shift 2
      ;;
    --xpi)
      if [[ $# -lt 2 ]]; then
        echo "--xpi requires a file path" >&2
        exit 2
      fi
      XPI_PATH="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [[ -n "$ARCHIVE" ]]; then
        echo "Only one input archive may be supplied" >&2
        exit 2
      fi
      ARCHIVE="$1"
      shift
      ;;
  esac
done

case "$CHANNEL" in
  esr|release) ;;
  *)
    echo "Unsupported channel '$CHANNEL'; choose esr or release" >&2
    exit 2
    ;;
esac

if [[ "$DOWNLOAD" -eq 1 ]]; then
  if [[ -n "$ARCHIVE" ]]; then
    echo "Use --download or an input archive, not both" >&2
    exit 2
  fi
  if [[ "$CHANNEL" == "esr" ]]; then
    PRODUCT="firefox-esr-latest-ssl"
  else
    PRODUCT="firefox-latest-ssl"
  fi
  TMP_ARCHIVE="$(mktemp /tmp/prism-firefox-XXXXXX)"
  echo "==> Downloading Firefox $CHANNEL (Gecko) Linux x64..."
  curl -fL --retry 3 --connect-timeout 20 \
    "https://download.mozilla.org/?product=$PRODUCT&os=linux64&lang=en-US" \
    -o "$TMP_ARCHIVE"
  ARCHIVE="$TMP_ARCHIVE"
fi

if [[ -z "$ARCHIVE" || ! -f "$ARCHIVE" ]]; then
  usage >&2
  exit 2
fi
if [[ ! -f "$XPI_PATH" ]]; then
  echo "Prizm Shield XPI not found: $XPI_PATH" >&2
  echo "Run 'python3 -m prism firefox --pack' from the repository root first." >&2
  exit 1
fi
if [[ "$CHANNEL" == "release" ]] && ! xpi_has_signature "$XPI_PATH"; then
  echo "Stock Release/Beta Firefox requires a Mozilla-signed XPI." >&2
  echo "Use --channel esr, or pass --xpi with an AMO-signed self-distributed XPI." >&2
  exit 1
fi

echo "==> Extracting Gecko runtime..."
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
tar -xf "$ARCHIVE" -C "$OUT_DIR" --strip-components=1
if [[ ! -x "$OUT_DIR/firefox" ]]; then
  echo "The archive did not produce an executable firefox binary" >&2
  exit 1
fi

PRIZM_ICON="$OUT_DIR/prizm-browser-icon.png"
python3 "$REPO_ROOT/tools/create_prizm_icon.py" "$PRIZM_ICON"
python3 "$REPO_ROOT/tools/brand_firefox_bundle.py" "$OUT_DIR" "$PRIZM_ICON"

echo "==> Applying Prizm policies, theme, and Prizm Shield extension..."
mkdir -p "$OUT_DIR/distribution/extensions" "$OUT_DIR/defaults/pref" "$OUT_DIR/prism-profile/chrome"

cp -f "$SCRIPT_DIR/distribution/policies.json" "$OUT_DIR/distribution/policies.json"
cp -f "$XPI_PATH" "$OUT_DIR/distribution/extensions/prism-shield@prism-browser.local.xpi"

# Bundle isolated Prizm profile defaults (user.js + userChrome.css + userContent.css).
if [[ "$CHANNEL" == "esr" ]]; then
  cp -f "$REPO_ROOT/prism/firefox/user.js" "$OUT_DIR/prism-profile/user.js"
  # This default is also present before the first profile is created. Stock
  # Release/Beta builds do not honor it; that channel uses a signed XPI above.
  cat > "$OUT_DIR/defaults/pref/prism.js" <<'EOF'
pref("xpinstall.signatures.required", false);
pref("extensions.autoDisableScopes", 0);
EOF
else
  # Do not leave an unsigned-extension override in a release profile.
  sed '/xpinstall\.signatures\.required/d; /extensions\.autoDisableScopes/d' \
    "$REPO_ROOT/prism/firefox/user.js" > "$OUT_DIR/prism-profile/user.js"
fi
cp -f "$REPO_ROOT/prism/firefox/userChrome.css" "$OUT_DIR/prism-profile/chrome/userChrome.css"
cp -f "$REPO_ROOT/prism/firefox/userContent.css" "$OUT_DIR/prism-profile/chrome/userContent.css"

cat > "$OUT_DIR/launch-prizm.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE="$HOME/.prism-browser/prism-gecko-profile"
mkdir -p "$PROFILE/chrome"
# user.js is intentionally refreshed so Prizm updates take effect on old profiles.
cp -f "$HERE/prism-profile/user.js" "$PROFILE/user.js"
cp -f "$HERE/prism-profile/chrome/userChrome.css" "$PROFILE/chrome/userChrome.css"
cp -f "$HERE/prism-profile/chrome/userContent.css" "$PROFILE/chrome/userContent.css"
exec "$HERE/firefox" -no-remote -profile "$PROFILE" "$@"
EOF
chmod +x "$OUT_DIR/launch-prizm.sh"

echo ""
echo "==> Done! Firefox $CHANNEL bundle created with Prizm Shield."
echo "    Launch Prizm Browser (Gecko) with:"
echo "      $OUT_DIR/launch-prizm.sh"
if [[ "$CHANNEL" == "release" ]]; then
  echo "    Release channel: XPI signature metadata was detected; verify the AMO signature before distribution."
else
  echo "    ESR channel: unsigned development extensions are enabled for this Prizm profile."
fi
