"""Unified CLI entrypoint for Prizm Browser (`python3 -m prism`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from prism import __version__


def _cmd_web(args: argparse.Namespace) -> None:
    from prism.web_server import run_web_server

    run_web_server(host=args.host, port=args.port, db_path=args.db, open_browser=args.open)


def _cmd_tui(args: argparse.Namespace) -> None:
    from prism.tui import dump_page, run_tui

    if args.dump:
        print(dump_page(args.url, width=args.width, ansi=not args.no_color, incognito=True))
        return
    run_tui(start_url=args.url, incognito=args.incognito)


def _cmd_desktop(args: argparse.Namespace) -> None:
    from prism.desktop import detect_backend, run_desktop

    if args.check:
        print(f"Detected desktop backend: {detect_backend()}")
        return
    run_desktop(start_url=args.url, port=args.port)


def _cmd_chromium(args: argparse.Namespace) -> None:
    from prism.desktop import chromium_webengine_backend, run_chromium

    if args.check:
        print(f"Chromium WebEngine backend: {chromium_webengine_backend() or 'not installed'}")
        return
    raise SystemExit(run_chromium(args.url))


def _cmd_firefox(args: argparse.Namespace) -> None:
    from prism.firefox_launcher import find_firefox, package_extension, run_firefox

    if args.pack:
        out = package_extension()
        print(f"Packaged Prizm Shield WebExtension: {out}")
        return
    if args.check:
        print(f"Detected Firefox binary: {find_firefox() or 'not found'}")
        return
    raise SystemExit(
        run_firefox(
            start_url=args.url,
            profile_dir=args.profile,
            incognito=args.incognito,
            prepare_only=args.prepare_only,
        )
    )


def _cmd_engine(args: argparse.Namespace) -> None:
    from prism.core.blocker import AdBlocker
    from prism.core.storage import ProfileStore
    from prism.engine import PrismEngine

    store = ProfileStore(incognito=True)
    blocker = AdBlocker(store)
    engine = PrismEngine(store=store, blocker=blocker)
    try:
        page = engine.load(args.url, viewport_width=args.width, theme=args.theme)
        mode = args.dump
        if mode == "text":
            txt, _ = page.to_text(width=max(40, int(args.width // 9)), ansi=not args.no_color)
            out = txt
        elif mode == "svg":
            out = page.to_svg()
        elif mode == "dom":
            out = json.dumps(page.dom.to_dict(max_depth=16), indent=2)
        elif mode == "css":
            out = json.dumps([r.to_dict() for r in page.author_css_rules], indent=2)
        elif mode == "layout":
            out = json.dumps(page.layout_root.to_dict(max_depth=14), indent=2)
        elif mode == "display":
            out = json.dumps([c.to_dict() for c in page.display_list], indent=2)
        else:
            out = json.dumps(
                {
                    "title": page.title,
                    "url": page.final_url,
                    "status": page.status,
                    "stats": {
                        "elements": page.dom.element_count(),
                        "css_rules": len(page.author_css_rules),
                        "display_commands": len(page.display_list),
                        "links": len(page.links),
                        "blocked": len(page.blocked_items),
                    },
                    "timings_ms": page.timings_ms,
                    "blocked_items": page.blocked_items,
                    "warnings": page.warnings,
                },
                indent=2,
            )
        if args.output:
            Path(args.output).write_text(out, encoding="utf-8")
            print(f"Wrote {mode} output to {args.output}")
        else:
            print(out)
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prism",
        description="Prizm Browser by Abdelrahman HomeLabs — Firefox/Gecko and Chromium editions, Web UI, TUI, and Engine",
    )
    parser.add_argument("--version", action="version", version=f"Prizm Browser {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_web = sub.add_parser("web", help="Launch the Web-based Browser UI & local proxy server")
    p_web.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_web.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_web.add_argument("--db", default=None, help="Custom SQLite profile path")
    p_web.add_argument("--open", action="store_true", help="Open UI in default browser")
    p_web.set_defaults(func=_cmd_web)

    p_tui = sub.add_parser("tui", help="Launch the interactive terminal (curses) browser")
    p_tui.add_argument("url", nargs="?", default="prism://newtab", help="Initial URL")
    p_tui.add_argument("--incognito", action="store_true", help="Start in private incognito mode")
    p_tui.add_argument("--dump", action="store_true", help="Render once and print to stdout")
    p_tui.add_argument("--width", type=int, default=88, help="Column width for --dump")
    p_tui.add_argument("--no-color", action="store_true", help="Disable ANSI colors in --dump")
    p_tui.set_defaults(func=_cmd_tui)

    p_desk = sub.add_parser("desktop", help="Launch the Desktop browser app")
    p_desk.add_argument("url", nargs="?", default="prism://newtab", help="Initial URL")
    p_desk.add_argument("--port", type=int, default=8765, help="Port for app-window mode")
    p_desk.add_argument("--check", action="store_true", help="Print detected backend and exit")
    p_desk.set_defaults(func=_cmd_desktop)

    p_chromium = sub.add_parser("chromium", help="Launch the fully branded Chromium/WebEngine edition")
    p_chromium.add_argument("url", nargs="?", default="prism://newtab", help="Initial URL")
    p_chromium.add_argument("--check", action="store_true", help="Check for the embedded Chromium WebEngine")
    p_chromium.set_defaults(func=_cmd_chromium)

    p_ff = sub.add_parser("firefox", help="Launch Prizm on the real Firefox (Gecko) engine")
    p_ff.add_argument("url", nargs="?", default="https://www.google.com", help="Initial URL")
    p_ff.add_argument("--profile", default=None, help="Custom Firefox profile directory")
    p_ff.add_argument("--incognito", action="store_true", help="Launch in Firefox Private Window")
    p_ff.add_argument("--prepare-only", action="store_true", help="Build profile & .xpi without launching")
    p_ff.add_argument("--pack", action="store_true", help="Package Prizm Shield extension as .xpi")
    p_ff.add_argument("--check", action="store_true", help="Print detected Firefox binary and exit")
    p_ff.set_defaults(func=_cmd_firefox)

    p_eng = sub.add_parser("engine", help="Run the from-scratch browser engine directly")
    p_eng.add_argument("url", nargs="?", default="prism://engine-demo", help="URL or file:// path")
    p_eng.add_argument(
        "--dump",
        choices=["summary", "text", "svg", "dom", "css", "layout", "display"],
        default="summary",
        help="Pipeline artifact to output",
    )
    p_eng.add_argument("--width", type=float, default=820.0, help="Viewport width in px")
    p_eng.add_argument("--theme", choices=["dark", "light"], default="dark", help="UA stylesheet theme")
    p_eng.add_argument("--no-color", action="store_true", help="Disable ANSI colors for text dump")
    p_eng.add_argument("-o", "--output", default=None, help="Save output to a file")
    p_eng.set_defaults(func=_cmd_engine)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        args = parser.parse_args(["web"])
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
