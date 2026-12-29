"""Entrypoint used to freeze the standalone Prizm Chromium Edition."""

from __future__ import annotations

import argparse

from prism import __version__
from prism.desktop import chromium_webengine_backend, run_chromium


def smoke_test() -> int:
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    app = QApplication(["prizm-chromium-smoke"])
    view = QWebEngineView()
    view.loadFinished.connect(lambda ok: app.exit(0 if ok else 1))
    QTimer.singleShot(20000, lambda: app.exit(2))
    view.setHtml("<!doctype html><title>Prizm Chromium smoke test</title><h1>Prizm Browser</h1>")
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(prog="Prizm Browser Chromium Edition")
    parser.add_argument("url", nargs="?", default="prism://newtab")
    parser.add_argument("--version", action="version", version=f"Prizm Browser {__version__} Chromium Edition")
    parser.add_argument("--check", action="store_true", help="Check that the embedded Chromium runtime is available")
    parser.add_argument("--smoke", action="store_true", help="Load a local page in the embedded Chromium engine")
    args = parser.parse_args()

    if args.check:
        backend = chromium_webengine_backend()
        print(f"Chromium WebEngine backend: {backend or 'not installed'}")
        return 0 if backend else 1
    if args.smoke:
        return smoke_test()
    return run_chromium(args.url)


if __name__ == "__main__":
    raise SystemExit(main())
