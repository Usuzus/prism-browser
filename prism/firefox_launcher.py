"""Launch Prism Browser on the real Firefox (Gecko) engine with custom UI, privacy user.js, and WebExtension."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

FIREFOX_DIR = Path(__file__).parent / "firefox"
EXTENSION_DIR = FIREFOX_DIR / "extension"
XPI_PATH = FIREFOX_DIR / "prism-shield.xpi"
DEFAULT_PROFILE_DIR = Path.home() / ".prism-browser" / "firefox-profile"

EXTENSION_ID = "prism-shield@prism-browser.local"


def _is_working_firefox(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    # Windows executable from WSL doesn't always respond nicely to headless --version in sandbox,
    # so accept existing .exe directly on Windows/WSL.
    if path.lower().endswith(".exe"):
        return True
    try:
        res = subprocess.run([path, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4)
        return res.returncode == 0
    except Exception:
        return False


def find_firefox() -> str | None:
    """Locate a working Firefox binary across Linux, WSL (Windows Firefox), macOS, and Windows."""
    candidates: list[str] = []
    for name in ("firefox-esr", "firefox", "firefox.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates.extend(
        [
            "/usr/lib/firefox/firefox",
            "/snap/bin/firefox",
            "/Applications/Firefox.app/Contents/MacOS/firefox",
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
            "/mnt/c/Program Files/Mozilla Firefox/firefox.exe",
            "/mnt/c/Program Files (x86)/Mozilla Firefox/firefox.exe",
        ]
    )
    for cand in candidates:
        if _is_working_firefox(cand):
            return cand
    return None


def package_extension(output_path: Path | None = None) -> Path:
    """Zip the Prism Shield WebExtension into an installable Firefox .xpi package."""
    dest = Path(output_path) if output_path else XPI_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(EXTENSION_DIR.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(EXTENSION_DIR).as_posix())
    return dest


def prepare_profile(profile_dir: Path | None = None) -> Path:
    """Create/update an isolated Prism Firefox profile with user.js, userChrome.css, userContent.css, and extension."""
    prof = Path(profile_dir) if profile_dir else DEFAULT_PROFILE_DIR
    chrome_dir = prof / "chrome"
    ext_install_dir = prof / "extensions"
    chrome_dir.mkdir(parents=True, exist_ok=True)
    ext_install_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(FIREFOX_DIR / "user.js", prof / "user.js")
    shutil.copy2(FIREFOX_DIR / "userChrome.css", chrome_dir / "userChrome.css")
    shutil.copy2(FIREFOX_DIR / "userContent.css", chrome_dir / "userContent.css")

    xpi = package_extension()
    shutil.copy2(xpi, ext_install_dir / f"{EXTENSION_ID}.xpi")
    return prof


def _to_windows_path(path: Path) -> str:
    try:
        res = subprocess.run(["wslpath", "-w", str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return str(path)


def run_firefox(
    start_url: str = "https://www.google.com",
    profile_dir: str | None = None,
    incognito: bool = False,
    prepare_only: bool = False,
) -> int:
    """Prepare Prism's Firefox profile & extension and launch real Firefox (Gecko)."""
    try:
        prof = prepare_profile(Path(profile_dir) if profile_dir else None)
    except OSError:
        # Read-only HOME fallback: build inside project dir
        fallback = Path(__file__).parent / "firefox" / "profile-ready"
        prof = prepare_profile(fallback)

    xpi = package_extension()
    print(f"Prism Firefox profile ready: {prof}")
    print(f"Prism Shield extension (.xpi): {xpi}")
    print("Note: this XPI is unsigned. Use Firefox ESR/Developer/Nightly or an "
          "explicitly unbranded build; stock Release/Beta requires an AMO-signed XPI.")

    if prepare_only:
        return 0

    ff = find_firefox()
    if not ff:
        print("\nReal Firefox binary was not found on this machine.")
        print("Install Firefox first:")
        print("  • Windows: winget install Mozilla.Firefox")
        print("  • Ubuntu/Debian: sudo apt install firefox   (or: sudo snap install firefox)")
        print("  • macOS: brew install --cask firefox")
        print("\nThen re-run:  python3 -m prism firefox")
        print(f"Or load the extension manually in Firefox via about:debugging → {EXTENSION_DIR / 'manifest.json'}")
        return 1

    prof_arg = _to_windows_path(prof) if ff.lower().endswith(".exe") else str(prof)
    cmd = [ff, "-no-remote", "-profile", prof_arg]
    if incognito:
        cmd.append("-private-window")
    if start_url:
        cmd.append(start_url)

    print(f"Launching real Firefox (Gecko): {ff}")
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0
