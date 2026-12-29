# Prizm Browser with a real Firefox (Gecko) engine

This directory builds or repackages **Firefox/Gecko**, not Chromium. There are two
distinct products; the workflow names them explicitly.

## 1. Portable ESR bundle (recommended for cloud/low-spec builds)

`package-prebuilt.sh` and `package-prebuilt.ps1` download Mozilla's Firefox ESR
binary and add Prizm policies, an isolated profile, the Prizm theme, and
`prism-shield.xpi`. The packaging step also changes Firefox's native application
name, vendor, window identity, and bundled browser icon to Prizm. This is a
**portable repack of Firefox ESR**, not a compiled custom fork and not Chromium.

The bundled profile opens on Prizm's custom new-tab page, and the browser
toolbar is styled with a visible Prizm identity badge, custom colors, and
rounded tabs/address bar. Gecko remains the browser engine; this is a visual
rebrand of Firefox ESR, not a separately implemented browser interface.

```bash
# From the repository root on Linux/WSL
python3 -m prism firefox --pack
./firefox-fork/package-prebuilt.sh --download --channel esr
./firefox-fork/dist/PrizmBrowser/launch-prizm.sh
```

On Windows, run the same steps in PowerShell:

```powershell
python -m prism firefox --pack
./firefox-fork/package-prebuilt.ps1 -Download -Channel esr
./firefox-fork/dist/PrizmBrowser/launch-prizm.bat
```

The Windows installer is extracted with 7-Zip; its `core\` directory contains
the portable `firefox.exe` files. Install 7-Zip if it is not already available.

On minimal Ubuntu/WSL installations, Firefox may also need its ALSA runtime
library (`libasound2t64` on Ubuntu 24.04, or `libasound2` on older releases).
Install the distribution's Firefox runtime dependencies if the binary reports a
missing `libasound.so.2`; the portable archive does not bundle that system library.

The GitHub release packages the browser as one download per platform:
`prizm-browser-linux-x64.run` self-extracts into the user's local data directory,
and `prizm-browser-windows-x64.exe` embeds the Firefox bundle and extracts it to
the user's Local AppData on first launch. The Linux launcher requires `tar` and
the host libraries Firefox normally needs. On Linux, mark the download executable
before launching it:

```bash
chmod +x prizm-browser-linux-x64.run
./prizm-browser-linux-x64.run
```

## 2. Compiled Prizm Firefox source fork (Linux/WSL)

`build.sh` clones `mozilla-firefox/firefox`, overlays Prizm native product
metadata, Fluent strings, application icons, and About-page artwork, then runs
Mozilla's full bootstrap, `mach build`, and `mach package`. This compiles Gecko
from source; it is not the portable binary repack described above.

```bash
# Full Gecko source build; requires substantial free disk space and memory
./firefox-fork/build.sh

# Faster artifact build (does not compile Gecko)
PRISM_FF_BRANCH=esr153 ./firefox-fork/build.sh --artifact
```

Artifact builds download matching prebuilt C++/Rust components. They cannot
change compiled C, C++, or Rust source. A full build is required for those
changes. The resulting portable directory is
`firefox-fork/firefox-source/obj-prism/dist/bin`, with
`launch-prizm.sh` inside it.

The build script reuses the source checkout and object directory for incremental
recompilation. Rerun the same command after changing browser sources; already
applied local patches are skipped. To build another Firefox branch without
changing the existing checkout, set `PRISM_FF_SRC` to a separate path.

A fully compiled custom **Windows** fork is not implemented by the current
workflow. Selecting `source-fork` in GitHub Actions compiles and publishes the
Linux executable from Firefox source; its Windows job remains a Prizm-branded
portable ESR repack. Select `prebuilt` only when portable repacks are desired
for both platforms. Full Linux source builds need more disk space than the
artifact or prebuilt modes and may exceed standard hosted-runner limits.

## Unsigned `prism-shield.xpi`: release vs ESR vs fork

| Firefox build | What Prizm must do |
| --- | --- |
| Stock Release or Beta | Use a Mozilla/AMO-signed XPI. The preference `xpinstall.signatures.required=false` is not a supported workaround. |
| Firefox ESR | The bundled unsigned development XPI is supported when `xpinstall.signatures.required` is false. The prebuilt scripts use ESR by default and install that preference in the Prizm profile/default prefs. |
| Nightly, Developer Edition, or an explicitly unbranded fork | Unsigned development extensions can be supported, depending on the build configuration. |
| Non-ESR Release/Beta source fork | Use a signed XPI, or explicitly set `PRISM_ALLOW_UNSIGNED=1` for a private development fork. The latter disables signing enforcement and is a security trade-off. |

For a release-channel portable repack, provide an AMO-signed self-distributed
XPI explicitly:

```bash
./firefox-fork/package-prebuilt.sh --download --channel release --xpi /path/to/signed.xpi
```

```powershell
./firefox-fork/package-prebuilt.ps1 -Download -Channel release -XpiPath "C:\path\signed.xpi"
```

The scripts check for XPI signature metadata before allowing a release repack;
they do not replace Mozilla's cryptographic signing/review process. For a
source build, `PRISM_XPI` can select a signed XPI. Otherwise an unsigned XPI is
accepted only for ESR/Nightly builds or with the explicit override above.

## GitHub Actions

Open **Actions → Build Prizm Browser (Firefox/Gecko Fork) → Run workflow**:

- `mode: source-fork` compiles Firefox source on Linux; Windows remains a
  portable ESR repack.
- `mode: prebuilt` builds portable ESR bundles for Linux and Windows.
- `mode: artifact` builds the Linux source/artifact fork; the Windows job still
  builds the portable ESR zip.
- Download `prizm-browser-windows-x64.zip` from the completed workflow run.
  Extract it and run `launch-prizm.bat`.

The extension is packaged by `python3 -m prism firefox --pack` (or `python` on
Windows) before either build path runs.
