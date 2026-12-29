#!/usr/bin/env python3
"""Apply Prizm's native product identity and icon to a portable Firefox bundle."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path


APP_VALUES = {
    "Name": "Prizm Browser",
    "Vendor": "Abdelrahman HomeLabs",
    "RemotingName": "prizm-browser",
}


def brand_bundle(bundle: Path, icon: Path) -> None:
    app_ini = bundle / "application.ini"
    if not app_ini.is_file():
        raise FileNotFoundError(f"Firefox application metadata not found: {app_ini}")

    text = app_ini.read_text(encoding="utf-8")
    app_match = re.search(r"(?ms)^\[App\]\s*$([\s\S]*?)(?=^\[|\Z)", text)
    if not app_match:
        raise ValueError(f"Firefox application metadata has no [App] section: {app_ini}")

    app_section = app_match.group(1)
    for key, value in APP_VALUES.items():
        pattern = re.compile(rf"(?m)^{re.escape(key)}=.*$")
        app_section, count = pattern.subn(f"{key}={value}", app_section)
        if count != 1:
            raise ValueError(f"Expected one {key}= entry in [App] in {app_ini}, found {count}")

    text = text[: app_match.start(1)] + app_section + text[app_match.end(1) :]
    app_ini.write_text(text, encoding="utf-8", newline="")

    if not icon.is_file():
        raise FileNotFoundError(f"Prizm icon not found: {icon}")
    icon_dirs = [bundle / "browser" / "chrome" / "icons" / "default"]
    secondary_icons = bundle / "chrome" / "icons" / "default"
    if secondary_icons.is_dir():
        icon_dirs.append(secondary_icons)
    replaced = 0
    for icon_dir in icon_dirs:
        icon_dir.mkdir(parents=True, exist_ok=True)
        targets = list(icon_dir.glob("*.png"))
        if not targets:
            targets = [icon_dir / "default128.png"]
        for target in targets:
            shutil.copyfile(icon, target)
            replaced += 1
    if replaced == 0:
        raise RuntimeError(f"Could not install Prizm icons into {bundle}")


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: brand_firefox_bundle.py <Firefox bundle directory> <Prizm icon.png>")
    brand_bundle(Path(sys.argv[1]), Path(sys.argv[2]))


if __name__ == "__main__":
    main()
