#!/usr/bin/env bash
# Build Prizm Browser as a standalone fork of Mozilla Firefox (Gecko) — Linux/WSL.
#
# Full builds compile Gecko and need a large disk/toolchain. Artifact builds
# download matching prebuilt C++/Rust components and are limited to JS/HTML/CSS
# and string/branding changes; they cannot change compiled source code.
#
# Usage:
#   ./build.sh              # clone Firefox ESR & build standalone Prizm Browser
#   ./build.sh --artifact   # UI/branding build using prebuilt Gecko components
#
# PRISM_FF_BRANCH selects the Firefox source branch (default: esr153).
# PRISM_XPI can point to an AMO-signed XPI. For an explicitly unsigned
# non-ESR release/beta fork, set PRISM_ALLOW_UNSIGNED=1; this weakens add-on
# signing enforcement and is intended only for a private development fork.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SRC_DIR="${PRISM_FF_SRC:-$SCRIPT_DIR/firefox-source}"
BRANCH="${PRISM_FF_BRANCH:-esr153}"
XPI_PATH="${PRISM_XPI:-$REPO_ROOT/prism/firefox/prism-shield.xpi}"
ARTIFACT_MODE=0
PREPARE_ONLY=0
PACKAGE_ONLY=0
ALLOW_UNSIGNED="${PRISM_ALLOW_UNSIGNED:-0}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --artifact)
      ARTIFACT_MODE=1
      ;;
    --prepare-only)
      PREPARE_ONLY=1
      ;;
    --package-only)
      PACKAGE_ONLY=1
      ;;
    -h|--help)
      sed -n '2,18p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
  shift
done
if [[ "$PREPARE_ONLY" -eq 1 && "$PACKAGE_ONLY" -eq 1 ]] ||
   [[ "$ARTIFACT_MODE" -eq 1 && ( "$PREPARE_ONLY" -eq 1 || "$PACKAGE_ONLY" -eq 1 ) ]]; then
  echo "--artifact, --prepare-only, and --package-only cannot be combined." >&2
  exit 2
fi

# Keep paths stable when the build changes its working directory below.
[[ "$SRC_DIR" == /* ]] || SRC_DIR="$PWD/$SRC_DIR"
[[ "$XPI_PATH" == /* ]] || XPI_PATH="$PWD/$XPI_PATH"

echo "==> Prizm Browser (Firefox/Gecko Fork Builder)"
echo "    Source dir: $SRC_DIR"
echo "    Branch:     $BRANCH"
echo "    Build mode: $([[ "$ARTIFACT_MODE" -eq 1 ]] && echo artifact || echo full)"

FREE_GB="$(df -BG "$SCRIPT_DIR" | awk 'NR==2 {gsub("G","",$4); print $4}')"
if [[ "$ARTIFACT_MODE" -eq 0 && "$FREE_GB" =~ ^[0-9]+$ && "$FREE_GB" -lt 45 ]]; then
  echo "WARNING: Only ${FREE_GB} GB free. A full Gecko build normally needs ~50 GB free disk space." >&2
fi

if [[ ! -f "$XPI_PATH" ]]; then
  echo "Prizm Shield XPI not found: $XPI_PATH" >&2
  echo "Run 'python3 -m prism firefox --pack' from the repository root first." >&2
  exit 1
fi

# 1. Clone Mozilla Firefox source (shallow clone for speed).
if [[ "$PACKAGE_ONLY" -eq 0 ]]; then
  if [[ ! -d "$SRC_DIR/.git" ]]; then
    echo "==> Cloning Mozilla Firefox ($BRANCH)..."
    git clone --depth 1 --branch "$BRANCH" https://github.com/mozilla-firefox/firefox.git "$SRC_DIR"
  else
    CURRENT_BRANCH="$(git -C "$SRC_DIR" branch --show-current)"
    if [[ -n "$CURRENT_BRANCH" && "$CURRENT_BRANCH" != "$BRANCH" ]]; then
      echo "Firefox source checkout is on '$CURRENT_BRANCH', but '$BRANCH' was requested." >&2
      echo "Set PRISM_FF_SRC to a separate checkout path to build another branch." >&2
      exit 1
    fi
    echo "==> Reusing Firefox source at $SRC_DIR"
  fi
elif [[ ! -d "$SRC_DIR/.git" ]]; then
  echo "Firefox source checkout does not exist: $SRC_DIR" >&2
  exit 1
fi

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

XPI_IS_SIGNED=0
if xpi_has_signature "$XPI_PATH"; then
  XPI_IS_SIGNED=1
fi
VERSION_DISPLAY="$(cat "$SRC_DIR/browser/config/version_display.txt" 2>/dev/null || true)"
IS_ESR=0
IS_NIGHTLY=0
[[ "$VERSION_DISPLAY" == *esr* ]] && IS_ESR=1
[[ "$VERSION_DISPLAY" == *a1* ]] && IS_NIGHTLY=1

# Firefox requires signing for non-ESR release/beta milestones. Do not create
# a bundle that silently contains an extension the browser will reject.
if [[ "$XPI_IS_SIGNED" -eq 0 && "$IS_ESR" -eq 0 && "$IS_NIGHTLY" -eq 0 && "$ALLOW_UNSIGNED" != "1" ]]; then
  echo "Unsigned Prizm Shield requires an ESR or Nightly source build." >&2
  echo "Choose an ESR/Nightly branch, provide PRISM_XPI with an AMO-signed XPI," >&2
  echo "or explicitly set PRISM_ALLOW_UNSIGNED=1 for a private non-ESR fork." >&2
  exit 1
fi
if [[ "$ALLOW_UNSIGNED" == "1" && "$XPI_IS_SIGNED" -eq 0 && "$IS_ESR" -eq 0 && "$IS_NIGHTLY" -eq 0 ]]; then
  echo "WARNING: PRISM_ALLOW_UNSIGNED=1 disables add-on signing enforcement for this fork." >&2
fi

# 2. Apply Prizm branding without deleting an existing source directory.
if [[ "$PACKAGE_ONLY" -eq 0 ]]; then
BRAND_DST="$SRC_DIR/browser/branding/prism"
mkdir -p "$BRAND_DST/locales/en-US" "$BRAND_DST/content"
cp -r "$SRC_DIR/browser/branding/unofficial/." "$BRAND_DST/"
cp -f "$SCRIPT_DIR/branding/prism/configure.sh" "$BRAND_DST/configure.sh"
cp -f "$SCRIPT_DIR/branding/prism/locales/en-US/brand.ftl" "$BRAND_DST/locales/en-US/brand.ftl"
cp -f "$SCRIPT_DIR/branding/prism/locales/en-US/brand.properties" "$BRAND_DST/locales/en-US/brand.properties"
cp -f "$SCRIPT_DIR/branding/prism/content/"* "$BRAND_DST/content/"
for size in 16 22 24 32 48 64 128 256; do
  python3 "$REPO_ROOT/tools/create_prizm_icon.py" "$BRAND_DST/default${size}.png" "$size"
done
for size in 1 2; do
  DIMENSION=$((128 * size))
  SUFFIX=""
  [[ "$size" -eq 2 ]] && SUFFIX="@2x"
  python3 "$REPO_ROOT/tools/create_prizm_icon.py" \
    "$BRAND_DST/content/about-logo${SUFFIX}.png" "$DIMENSION"
  python3 "$REPO_ROOT/tools/create_prizm_icon.py" \
    "$BRAND_DST/content/about-logo-private${SUFFIX}.png" "$DIMENSION"
done
python3 "$REPO_ROOT/tools/create_prizm_icon.py" "$BRAND_DST/content/about.png" 256
python3 "$REPO_ROOT/tools/create_prizm_icon.py" "$BRAND_DST/firefox.ico"
cp -f "$BRAND_DST/firefox.ico" "$BRAND_DST/firefox64.ico"
cp -f "$BRAND_DST/firefox.ico" "$BRAND_DST/document.ico"

# 3. Install mozconfig and explicit extension/signing settings.
cp -f "$SCRIPT_DIR/mozconfig" "$SRC_DIR/mozconfig"
if [[ "$ARTIFACT_MODE" -eq 1 ]]; then
  echo "ac_add_options --enable-artifact-builds" >> "$SRC_DIR/mozconfig"
fi
if [[ "$XPI_IS_SIGNED" -eq 0 && "$IS_ESR" -eq 0 && "$IS_NIGHTLY" -eq 0 ]]; then
  cat >> "$SRC_DIR/mozconfig" <<'EOF'

# Explicit private-fork override requested through PRISM_ALLOW_UNSIGNED=1.
export MOZ_REQUIRE_SIGNING=False
ac_add_options --allow-addon-sideload
ac_add_options --with-unsigned-addon-scopes=app system
EOF
elif [[ "$XPI_IS_SIGNED" -eq 1 && "$IS_ESR" -eq 0 && "$IS_NIGHTLY" -eq 0 ]]; then
  # A signed XPI can be sideloaded into a non-ESR custom release build.
  echo "ac_add_options --allow-addon-sideload" >> "$SRC_DIR/mozconfig"
fi

# 4. Apply custom patches. Skip patches already applied by an earlier build;
# conflicts are errors, not warnings, because partial builds are misleading.
if [[ -d "$SCRIPT_DIR/patches" ]]; then
  shopt -s nullglob
  for patch in "$SCRIPT_DIR/patches"/*.patch; do
    echo "==> Applying patch: $(basename "$patch")"
    if git -C "$SRC_DIR" apply --reverse --check "$patch" >/dev/null 2>&1; then
      echo "    Already applied; skipping."
    else
      git -C "$SRC_DIR" apply --check "$patch"
      git -C "$SRC_DIR" apply "$patch"
    fi
  done
  shopt -u nullglob
fi
fi

# 5. Build. Artifact mode needs only the source checkout and matching Mozilla
# artifacts; avoid the full system toolchain bootstrap in that mode.
cd "$SRC_DIR"
if [[ "$PACKAGE_ONLY" -eq 0 ]]; then
  if [[ "$ARTIFACT_MODE" -eq 0 ]]; then
    ./mach --no-interactive bootstrap --application-choice=browser
  else
    echo "==> Artifact mode: skipping full toolchain bootstrap"
  fi
  if [[ "$PREPARE_ONLY" -eq 1 ]]; then
    ./mach configure
    echo "==> Firefox source checkout configured and ready for incremental build steps."
    exit 0
  fi
  ./mach build
fi

# 6. Add Prizm policies, profile defaults, and the extension before packaging.
DIST_BIN="$SRC_DIR/obj-prism/dist/bin"
if [[ ! -d "$DIST_BIN" ]]; then
  echo "Firefox build did not produce $DIST_BIN" >&2
  exit 1
fi
mkdir -p "$DIST_BIN/distribution/extensions" "$DIST_BIN/defaults/pref" "$DIST_BIN/prism-profile/chrome"
cp -f "$SCRIPT_DIR/distribution/policies.json" "$DIST_BIN/distribution/policies.json"
cp -f "$XPI_PATH" "$DIST_BIN/distribution/extensions/prism-shield@prism-browser.local.xpi"

if [[ "$XPI_IS_SIGNED" -eq 1 ]]; then
  # A signed XPI does not need the unsigned-development preference.
  sed '/xpinstall\.signatures\.required/d; /extensions\.autoDisableScopes/d' \
    "$REPO_ROOT/prism/firefox/user.js" > "$DIST_BIN/prism-profile/user.js"
else
  cp -f "$REPO_ROOT/prism/firefox/user.js" "$DIST_BIN/prism-profile/user.js"
  cat > "$DIST_BIN/defaults/pref/prism.js" <<'EOF'
pref("xpinstall.signatures.required", false);
pref("extensions.autoDisableScopes", 0);
EOF
fi
cp -f "$REPO_ROOT/prism/firefox/userChrome.css" "$DIST_BIN/prism-profile/chrome/userChrome.css"
cp -f "$REPO_ROOT/prism/firefox/userContent.css" "$DIST_BIN/prism-profile/chrome/userContent.css"

cat > "$DIST_BIN/launch-prizm.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE="$HOME/.prism-browser/prism-gecko-profile"
mkdir -p "$PROFILE/chrome"
cp -f "$HERE/prism-profile/user.js" "$PROFILE/user.js"
cp -f "$HERE/prism-profile/chrome/userChrome.css" "$PROFILE/chrome/userChrome.css"
cp -f "$HERE/prism-profile/chrome/userContent.css" "$PROFILE/chrome/userContent.css"
if [[ -x "$HERE/prizm" ]]; then
  BROWSER="$HERE/prizm"
elif [[ -x "$HERE/prism" ]]; then
  BROWSER="$HERE/prism"
elif [[ -x "$HERE/firefox" ]]; then
  BROWSER="$HERE/firefox"
else
  echo "Could not find the Prizm/Firefox executable in $HERE" >&2
  exit 1
fi
exec "$BROWSER" -no-remote -profile "$PROFILE" "$@"
EOF
chmod +x "$DIST_BIN/launch-prizm.sh"

./mach package

if [[ -x "$DIST_BIN/prizm" ]]; then
  PRISM_BINARY="prizm"
elif [[ -x "$DIST_BIN/prism" ]]; then
  PRISM_BINARY="prism"
elif [[ -x "$DIST_BIN/firefox" ]]; then
  PRISM_BINARY="firefox"
else
  echo "Could not find the Prizm/Firefox executable in $DIST_BIN" >&2
  exit 1
fi

echo ""
echo "==> Done! Launch your standalone Prizm Browser with:"
echo "    $DIST_BIN/launch-prizm.sh"
echo "    Packaged browser binary: $DIST_BIN/$PRISM_BINARY"
echo "    Installers/archives are in $SRC_DIR/obj-prism/dist/"
