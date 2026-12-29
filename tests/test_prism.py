"""Comprehensive unit and integration tests for Prizm Browser."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from prism import __version__
from prism.core.blocker import AdBlocker
from prism.core.css_engine import build_style_tree, compute_specificity, matches_selector, parse_color, parse_css
from prism.core.fetcher import Fetcher, resolve_input
from prism.core.html_parser import parse_html
from prism.core.layout import compute_layout
from prism.core.painter import build_display_list, render_svg, render_text
from prism.core.storage import ProfileStore
from prism.desktop import _newtab_html, detect_backend
from prism.engine import PrismEngine
from prism.tui import dump_page
from prism.web_server import create_server, rewrite_html_for_proxy


class TestHTMLParser(unittest.TestCase):
    def test_parses_nested_void_entities_and_raw_text(self) -> None:
        html = """<!DOCTYPE html>
        <html>
          <head><title>Hello &amp; World</title><style>p { color: red; }</style></head>
          <body>
            <!-- comment -->
            <div id="main" class="card hero">
              <h1>Title</h1>
              <p>First<br>Second <a href="https://example.com">Link &lt;1&gt;</a></p>
              <p>Auto-closed previous p
              <div>After p</div>
              <script>if (1 < 2) { console.log("ok"); }</script>
            </div>
          </body>
        </html>"""
        doc, warnings = parse_html(html)
        self.assertEqual(doc.get_title(), "Hello & World")
        self.assertEqual(len(doc.extract_styles()), 1)
        links = doc.extract_links()
        self.assertEqual(links[0]["href"], "https://example.com")
        self.assertEqual(links[0]["text"], "Link <1>")
        main = doc.query_selector("#main.hero")
        self.assertIsNotNone(main)
        assert main is not None
        self.assertEqual(main.tag, "div")
        self.assertEqual(len(doc.query_selector_all("p")), 2)
        self.assertIsInstance(warnings, list)


class TestCSSEngine(unittest.TestCase):
    def test_specificity_cascade_and_shorthand(self) -> None:
        doc, _ = parse_html('<div id="app" class="wrap"><p class="lead">Hello</p></div>')
        css = """
        p { color: blue; margin: 10px 20px; }
        .wrap p.lead { color: #10b981; padding: 4px; }
        #app > p { font-weight: bold; border: 2px solid #6366f1; }
        """
        styled_root, rules, style_map = build_style_tree(doc, [css], theme="dark")
        self.assertEqual(len(rules), 3)
        p = doc.query_selector("p.lead")
        assert p is not None
        st = style_map[p.node_id]
        self.assertEqual(st.get("color"), "#10b981")
        self.assertEqual(st.get("font-weight"), "bold")
        self.assertEqual(st.get("margin-top"), "10px")
        self.assertEqual(st.get("margin-right"), "20px")
        self.assertEqual(st.get("border-top-width"), "2px")
        self.assertGreater(compute_specificity("#id .cls p"), compute_specificity(".cls p"))
        self.assertEqual(parse_color("#f0a"), "#ff00aa")
        self.assertEqual(parse_color("rgb(16, 185, 129)"), "#10b981")
        self.assertTrue(matches_selector(p, "#app > p.lead"))

    def test_inline_style_and_important(self) -> None:
        doc, _ = parse_html('<p class="x" style="color: red;">Hi</p>')
        _, _, style_map = build_style_tree(doc, [".x { color: blue !important; }"])
        p = doc.query_selector("p")
        assert p is not None
        self.assertEqual(style_map[p.node_id].get("color"), "#3b82f6")


class TestLayoutAndPainter(unittest.TestCase):
    def test_layout_display_svg_and_text(self) -> None:
        html = """<html><head><title>Demo</title><style>.box { padding: 12px; margin: 10px; border: 1px solid #fff; }</style></head>
        <body><div class="box"><h1>Heading</h1><p>Paragraph with <a href="prism://welcome">a link</a>.</p>
        <ul><li>One</li><li>Two</li></ul><pre>print(42)</pre></div></body></html>"""
        doc, _ = parse_html(html)
        styled, _, _ = build_style_tree(doc, doc.extract_styles(), theme="dark")
        layout, box_map = compute_layout(styled, viewport_width=640.0)
        self.assertGreater(layout.content.height, 80.0)
        self.assertTrue(len(box_map) >= 4)

        cmds = build_display_list(layout)
        self.assertTrue(any(c.kind == "rect" for c in cmds))
        self.assertTrue(any(c.kind == "text" and c.data.get("href") == "prism://welcome" for c in cmds))

        svg = render_svg(layout)
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("Heading", svg)

        txt, links = render_text(doc, width=70, ansi=False)
        self.assertIn("HEADING", txt)
        self.assertIn("• One", txt)
        self.assertEqual(links[0]["href"], "prism://welcome")

    def test_hidden_inputs_light_bg_contrast_and_rtl(self) -> None:
        html = """<html><head><style>body { background-color: #ffffff; }</style></head>
        <body>
          <input type="hidden" name="ie" value="ISO-8859-1">
          <p dir="rtl">تسجيل الدخول</p>
          <table><tr><td>Cell</td></tr></table>
        </body></html>"""
        doc, _ = parse_html(html)
        styled, _, style_map = build_style_tree(doc, doc.extract_styles(), theme="dark")
        layout, _ = compute_layout(styled, viewport_width=640.0)
        cmds = build_display_list(layout)
        # Hidden input must never be painted
        self.assertFalse(any(c.kind == "text" and c.data.get("text") == "ISO-8859-1" for c in cmds))
        # Dark theme auto-switches to dark readable text on white author background
        p = doc.query_selector("p")
        assert p is not None
        self.assertEqual(style_map[p.node_id].get("color"), "#1e293b")
        # RTL: first word ("تسجيل") is placed to the RIGHT of second word ("الدخول")
        t1 = next(c for c in cmds if c.kind == "text" and c.data.get("text") == "تسجيل")
        t2 = next(c for c in cmds if c.kind == "text" and c.data.get("text") == "الدخول")
        self.assertGreater(t1.data["x"], t2.data["x"])


class TestBlockerAndStorage(unittest.TestCase):
    def test_storage_persistence_and_incognito_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "profile.db"
            store = ProfileStore(db_path=db_path)
            inc = ProfileStore(incognito=True, seed_from=store)
            store.record_history("Main Site", "https://example.com")
            inc.record_history("Secret Site", "https://secret.example")
            self.assertEqual(len(store.list_history()), 1)
            self.assertEqual(len(inc.list_history()), 1)
            self.assertFalse(any(h["url"] == "https://secret.example" for h in store.list_history()))
            # Bookmark toggle
            res1 = store.toggle_bookmark("Docs", "https://docs.example")
            self.assertTrue(res1["bookmarked"])
            res2 = store.toggle_bookmark("Docs", "https://docs.example")
            self.assertFalse(res2["bookmarked"])
            # Custom rule + shortcut
            rule = store.add_custom_block_rule("||evil-ads.test^")
            self.assertTrue(rule["enabled"])
            sc = store.add_shortcut("Test", "https://test.example", "T", "#10b981")
            self.assertTrue(store.delete_shortcut(sc["id"]))
            store.close()
            inc.close()

    def test_adblocker_rules_allowlist_and_html_sanitize(self) -> None:
        store = ProfileStore(incognito=True)
        blocker = AdBlocker(store)
        self.assertTrue(blocker.should_block("https://doubleclick.net/ad.js", record=True).blocked)
        cleaned, removed = blocker.strip_tracking_params("https://example.com/?a=1&utm_source=x&fbclid=y")
        self.assertEqual(cleaned, "https://example.com/?a=1")
        self.assertEqual(set(removed), {"utm_source", "fbclid"})

        html = '<script src="https://www.google-analytics.com/analytics.js"></script><div class="ad-banner">Buy!</div><p>Safe</p>'
        out, items = blocker.sanitize_html(html, "https://news.example", page_host="news.example")
        self.assertIn("Safe", out)
        self.assertNotIn("Buy!", out)
        self.assertEqual(len(items), 2)

        store.set_allowlisted("news.example", True)
        blocker.reload()
        self.assertFalse(blocker.should_block("https://doubleclick.net/ad.js", page_host="news.example").blocked)
        store.close()


class TestChromiumEdition(unittest.TestCase):
    def test_chromium_check_command_reports_webengine_backend(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "prism", "chromium", "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Chromium WebEngine backend:", result.stdout)
        version = subprocess.run(
            [sys.executable, "-m", "prism", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn(__version__, version.stdout)

    def test_frozen_chromium_entrypoint_exposes_runtime_check(self) -> None:
        entrypoint = Path(__file__).resolve().parents[1] / "prizm_chromium.py"
        version = subprocess.run(
            [sys.executable, str(entrypoint), "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn(f"Prizm Browser {__version__} Chromium Edition", version.stdout)
        result = subprocess.run(
            [sys.executable, str(entrypoint), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn("Chromium WebEngine backend:", result.stdout)
        self.assertIn(result.returncode, (0, 1))

    def test_chromium_newtab_is_branded_configurable_and_escapes_shortcut_content(self) -> None:
        store = ProfileStore(incognito=True)
        blocker = AdBlocker(store)
        store.update_settings({"search_engine": "https://search.example/?q={query}", "show_clock": False})
        store.add_shortcut('<script>alert("x")</script>', "https://example.com", "<img>", "#112233")
        store.add_shortcut("Unsafe color", "https://evil.example", "x", "red")
        page = _newtab_html(store, blocker, dark=True, incognito=False)
        self.assertIn("Chromium edition", page)
        self.assertIn("https://search.example/?q={query}", page)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", page)
        self.assertIn("&lt;img&gt;", page)
        self.assertIn("--shortcut-color:#112233", page)
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("https://evil.example", page)
        self.assertIn("textContent=false?", page)
        store.close()

    def test_chromium_private_profile_keeps_history_and_block_logs_ephemeral(self) -> None:
        regular = ProfileStore(db_path=":memory:")
        private = ProfileStore(incognito=True, seed_from=regular)
        private_blocker = AdBlocker(private)
        private.record_history("Private page", "https://private.example", mode="chromium")
        self.assertTrue(
            private_blocker.should_block(
                "https://doubleclick.net/ad.js",
                page_host="private.example",
                record=True,
            ).blocked
        )
        self.assertEqual(regular.stats()["history_count"], 0)
        self.assertEqual(regular.stats()["blocked_count"], 0)
        self.assertEqual(private.stats()["history_count"], 1)
        self.assertEqual(private.stats()["blocked_count"], 1)
        private.close()
        regular.close()

    def test_windows_icon_generator_writes_a_valid_icon_container(self) -> None:
        generator = Path(__file__).resolve().parents[1] / "tools" / "create_prizm_icon.py"
        with tempfile.TemporaryDirectory() as tmp:
            icon_path = Path(tmp) / "prizm.ico"
            subprocess.run([sys.executable, str(generator), str(icon_path)], check=True)
            icon = icon_path.read_bytes()
        self.assertEqual(icon[:6], b"\x00\x00\x01\x00\x01\x00")
        self.assertEqual(icon[6:10], bytes([64, 64, 0, 0]))
        self.assertIn(b"\x89PNG\r\n\x1a\n", icon)


class TestFirefoxEdition(unittest.TestCase):
    def test_source_build_chunk_marks_success_and_skips_completed_work(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            marker = root / "build-complete"
            invoked = root / "mach-invoked"
            mach = source / "mach"
            mach.write_text(f"#!/bin/sh\necho built >> '{invoked}'\n", encoding="utf-8")
            mach.chmod(0o755)
            env = {**os.environ, "PRISM_FF_SRC": str(source)}

            subprocess.run(
                ["bash", str(repo / "firefox-fork" / "build-chunk.sh"), str(marker)],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["bash", str(repo / "firefox-fork" / "build-chunk.sh"), str(marker)],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )

            self.assertTrue(marker.is_file())
            self.assertEqual(invoked.read_text(encoding="utf-8").splitlines(), ["built"])

    def test_source_build_chunk_stops_at_slice_limit_and_can_resume(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            marker = root / "build-complete"
            mach = source / "mach"
            mach.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
            mach.chmod(0o755)
            env = {
                **os.environ,
                "PRISM_FF_SRC": str(source),
                "PRIZM_BUILD_SLICE_SECONDS": "1",
                "PRIZM_BUILD_STOP_GRACE_SECONDS": "1",
            }

            result = subprocess.run(
                ["bash", str(repo / "firefox-fork" / "build-chunk.sh"), str(marker)],
                env=env,
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertIn("next workflow slice will resume", result.stdout)
            self.assertFalse(marker.exists())

            mach.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            subprocess.run(
                ["bash", str(repo / "firefox-fork" / "build-chunk.sh"), str(marker)],
                env=env,
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertTrue(marker.is_file())

    def test_source_workflow_uses_job_limit_and_internal_compile_slices(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        workflow = (repo / ".github" / "workflows" / "build-prism-firefox.yml").read_text(encoding="utf-8")
        compile_section = workflow.split("Package compiled Prizm Firefox source fork", 1)[0]
        self.assertIn("timeout-minutes: 360", workflow)
        self.assertNotIn("timeout-minutes: 45", compile_section)
        self.assertEqual(compile_section.count("PRIZM_BUILD_SLICE_SECONDS: \"2400\""), 6)

    def test_source_fork_contains_compiled_prizm_branding_assets(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        branding = repo / "firefox-fork" / "branding" / "prism"
        brand_strings = (branding / "locales" / "en-US" / "brand.ftl").read_text(encoding="utf-8")
        legacy_brand_strings = (branding / "locales" / "en-US" / "brand.properties").read_text(encoding="utf-8")
        configure = (branding / "configure.sh").read_text(encoding="utf-8")
        build_script = (repo / "firefox-fork" / "build.sh").read_text(encoding="utf-8")
        for path in ("content/about-logo.svg", "content/about-wordmark.svg", "content/firefox-wordmark.svg"):
            self.assertTrue((branding / path).is_file(), path)
        self.assertIn("-brand-full-name = Prizm Browser", brand_strings)
        self.assertIn("-vendor-short-name = Abdelrahman HomeLabs", brand_strings)
        self.assertIn("brandFullName=Prizm Browser", legacy_brand_strings)
        self.assertIn('MOZ_APP_DISPLAYNAME="Prizm Browser"', configure)
        self.assertIn("mach build", build_script)
        self.assertIn("default${size}.png", build_script)

    def test_prizm_png_generator_supports_native_firefox_icon_sizes(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        generator = repo / "tools" / "create_prizm_icon.py"
        with tempfile.TemporaryDirectory() as tmp:
            for size in (16, 32, 64, 128, 256):
                icon = Path(tmp) / f"prizm-{size}.png"
                subprocess.run([sys.executable, str(generator), str(icon), str(size)], check=True)
                png = icon.read_bytes()
                self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(int.from_bytes(png[16:20], "big"), size)
                self.assertEqual(int.from_bytes(png[20:24], "big"), size)

    def test_portable_bundle_branding_sets_native_identity_and_icon(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "PrizmBrowser"
            icon_dir = bundle / "browser" / "chrome" / "icons" / "default"
            icon_dir.mkdir(parents=True)
            (bundle / "application.ini").write_text(
                "[App]\nVendor=Mozilla\nName=Firefox\nRemotingName=firefox\nVersion=1\n\n[Other]\nName=untouched\n",
                encoding="utf-8",
            )
            (icon_dir / "default128.png").write_bytes(b"old Firefox icon")
            icon = root / "prizm.png"
            icon.write_bytes(b"Prizm icon")

            subprocess.run(
                [sys.executable, str(repo / "tools" / "brand_firefox_bundle.py"), str(bundle), str(icon)],
                check=True,
            )
            app_ini = (bundle / "application.ini").read_text(encoding="utf-8")
            branded_icon = (icon_dir / "default128.png").read_bytes()

        self.assertIn("Vendor=Abdelrahman HomeLabs", app_ini)
        self.assertIn("Name=Prizm Browser", app_ini)
        self.assertIn("RemotingName=prizm-browser", app_ini)
        self.assertIn("Name=untouched", app_ini)
        self.assertEqual(branded_icon, b"Prizm icon")

    def test_linux_single_file_launcher_uses_content_addressed_install(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        packager = repo / "firefox-fork" / "build-single-linux.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "PrizmBrowser"
            bundle.mkdir()
            browser = bundle / "firefox"
            browser.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            browser.chmod(0o755)
            launcher = bundle / "launch-prizm.sh"
            launcher.write_text("#!/bin/sh\necho launched\n", encoding="utf-8")
            launcher.chmod(0o755)
            executable = root / "prizm.run"
            subprocess.run([str(packager), str(bundle), "1.0.0", str(executable)], check=True)

            data_home = root / "data"
            env = {**os.environ, "XDG_DATA_HOME": str(data_home)}
            result = subprocess.run([str(executable)], env=env, capture_output=True, text=True, check=True)
            installs = list((data_home / "abdelrahman-homelabs" / "prizm-browser").iterdir())

        self.assertEqual(result.stdout.strip(), "launched")
        self.assertEqual(len(installs), 1)
        self.assertRegex(installs[0].name, r"^1\.0\.0-[0-9a-f]{16}$")


class TestFetcherAndEngine(unittest.TestCase):
    def test_resolve_input_and_engine_demo(self) -> None:
        self.assertEqual(resolve_input(""), "prism://newtab")
        self.assertEqual(resolve_input("example.com"), "https://example.com")
        self.assertEqual(resolve_input("localhost:8080/test"), "http://localhost:8080/test")
        self.assertIn("duckduckgo.com", resolve_input("python browser engine"))
        self.assertEqual(resolve_input("about:history"), "prism://history")

        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(incognito=True)
            store.update_settings({"downloads_dir": tmp})
            engine = PrismEngine(store=store)
            page = engine.load("prism://engine-demo", viewport_width=860, record_history=True)
            self.assertEqual(page.status, 200)
            self.assertIn("Prizm Engine", page.title)
            self.assertGreaterEqual(len(page.blocked_items), 2)  # simulated ads/trackers blocked!
            self.assertGreater(len(page.display_list), 20)
            dl = engine.fetcher.download("prism://welcome")
            self.assertEqual(dl["status"], "completed")
            self.assertTrue(Path(dl["path"]).is_file())
            store.close()

    def test_data_url_and_file_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "hello.html"
            f.write_text("<html><head><title>Local</title></head><body><h1>Hi Local</h1></body></html>", encoding="utf-8")
            store = ProfileStore(incognito=True)
            engine = PrismEngine(store=store)
            p_data = engine.load("data:text/html,<h1>Inline</h1>")
            self.assertIn("Inline", p_data.dom.inner_text())
            p_file = engine.load(f.as_uri())
            self.assertEqual(p_file.title, "Local")
            store.close()

    def test_tui_dump_and_desktop_detect(self) -> None:
        out = dump_page("prism://engine-demo", width=80, ansi=False, incognito=True)
        self.assertIn("PRIZM ENGINE SHOWCASE", out)
        self.assertIn("─── Links ───", out)
        self.assertIsInstance(detect_backend(), str)

    def test_firefox_profile_and_xpi_packaging(self) -> None:
        import zipfile
        from prism.firefox_launcher import EXTENSION_ID, package_extension, prepare_profile

        with tempfile.TemporaryDirectory() as tmp:
            xpi = package_extension(Path(tmp) / "test.xpi")
            self.assertTrue(xpi.is_file())
            with zipfile.ZipFile(xpi) as zf:
                names = set(zf.namelist())
                self.assertIn("manifest.json", names)
                self.assertIn("background.js", names)
                self.assertIn("newtab.html", names)
                self.assertIn("popup.html", names)
                manifest = json.loads(zf.read("manifest.json"))
                self.assertEqual(manifest["name"], "Prizm Browser Companion & Shield")
                self.assertEqual(manifest["browser_specific_settings"]["gecko"]["id"], EXTENSION_ID)
                newtab = zf.read("newtab.html").decode("utf-8")
                self.assertIn("PRIZM", newtab)
                self.assertIn("Powered by Gecko", newtab)

            prof = prepare_profile(Path(tmp) / "ff-profile")
            self.assertTrue((prof / "user.js").is_file())
            self.assertTrue((prof / "chrome" / "userChrome.css").is_file())
            self.assertTrue((prof / "chrome" / "userContent.css").is_file())
            self.assertTrue((prof / "extensions" / f"{EXTENSION_ID}.xpi").is_file())
            profile_prefs = (prof / "user.js").read_text(encoding="utf-8")
            self.assertIn('user_pref("browser.startup.homepage", "about:newtab");', profile_prefs)
            chrome_css = (prof / "chrome" / "userChrome.css").read_text(encoding="utf-8")
            self.assertIn('content: "◈  PRIZM";', chrome_css)

    @unittest.skipUnless(os.name == "posix", "Linux self-extracting launcher test")
    def test_single_file_linux_launcher_extracts_and_launches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "PrizmBrowser"
            bundle.mkdir()
            (bundle / "firefox").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            launcher = bundle / "launch-prizm.sh"
            launcher.write_text(
                "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$PRIZM_TEST_ARGS_FILE\"\n",
                encoding="utf-8",
            )
            os.chmod(bundle / "firefox", 0o755)
            os.chmod(launcher, 0o755)

            executable = root / "prizm-browser.run"
            builder = Path(__file__).resolve().parents[1] / "firefox-fork" / "build-single-linux.sh"
            subprocess.run([str(builder), str(bundle), "1.0.0", str(executable)], check=True)

            args_file = root / "args.txt"
            env = os.environ.copy()
            env["XDG_DATA_HOME"] = str(root / "data")
            env["PRIZM_TEST_ARGS_FILE"] = str(args_file)
            subprocess.run([str(executable), "https://example.com"], check=True, env=env)
            self.assertEqual(args_file.read_text(encoding="utf-8"), "https://example.com\n")


class TestWebServerAPI(unittest.TestCase):
    def test_live_http_api_and_proxy_rewrite(self) -> None:
        rewritten = rewrite_html_for_proxy(
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'">'
            '<a href="/next">Next</a><img src="/logo.png" srcset="/logo2.png 2x">'
            '<style>.x{background:url(/bg.png)}</style>',
            "https://example.com/dir/",
        )
        self.assertNotIn("Content-Security-Policy", rewritten)
        self.assertIn("/api/proxy?url=https%3A%2F%2Fexample.com%2Fnext", rewritten)
        self.assertIn('src="https://example.com/logo.png"', rewritten)
        self.assertIn('srcset="https://example.com/logo2.png 2x"', rewritten)
        self.assertIn("url(https://example.com/bg.png)", rewritten)

        with tempfile.TemporaryDirectory() as tmp:
            server, ctx = create_server(host="127.0.0.1", port=0, db_path=Path(tmp) / "web.db")
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                # Static UI loads
                with urllib.request.urlopen(f"{base}/") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn(b"Prizm Browser", r.read())

                # Health + bootstrap
                health = json.loads(urllib.request.urlopen(f"{base}/api/health").read())
                self.assertTrue(health["ok"])
                self.assertEqual(health["app"], "Prizm Browser")
                self.assertEqual(health["version"], __version__)
                boot = json.loads(urllib.request.urlopen(f"{base}/api/bootstrap").read())
                self.assertIn("settings", boot)

                # Engine load
                loaded = json.loads(urllib.request.urlopen(f"{base}/api/engine/load?url=prism%3A%2F%2Fengine-demo&width=820").read())
                self.assertEqual(loaded["status"], 200)
                self.assertGreaterEqual(len(loaded["blocked_items"]), 2)

                # Incognito history isolation over API
                req_inc = urllib.request.Request(
                    f"{base}/api/engine/load?url=prism%3A%2F%2Fwelcome&incognito=1&record=1"
                )
                urllib.request.urlopen(req_inc).read()
                hist_main = json.loads(urllib.request.urlopen(f"{base}/api/history").read())["history"]
                hist_inc = json.loads(urllib.request.urlopen(f"{base}/api/history?incognito=1").read())["history"]
                self.assertFalse(any(h["url"] == "prism://welcome" for h in hist_main))
                self.assertTrue(any(h["url"] == "prism://welcome" for h in hist_inc))

                # Sandbox render HTML
                req_sb = urllib.request.Request(
                    f"{base}/api/engine/render-html",
                    data=json.dumps({"html": "<h1>Sandbox Test</h1>", "width": 600}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                sb = json.loads(urllib.request.urlopen(req_sb).read())
                self.assertEqual(sb["title"], "Sandbox Test")

                # SVG endpoint
                with urllib.request.urlopen(f"{base}/api/engine/svg?url=prism%3A%2F%2Fengine-demo") as r:
                    self.assertIn("image/svg+xml", r.headers.get("Content-Type", ""))
                    self.assertIn(b"<svg", r.read())

                # Proxy internal page
                with urllib.request.urlopen(f"{base}/api/proxy?url=prism%3A%2F%2Fwelcome") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn(b"prism-proxy-loaded", r.read())
            finally:
                server.shutdown()
                server.server_close()
                ctx.close()


if __name__ == "__main__":
    unittest.main()
