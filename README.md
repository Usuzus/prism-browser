# Prizm Browser

**Prizm Browser** is an independent browser project by **Abdelrahman HomeLabs**,
with Firefox/Gecko and Chromium editions, its own browser UI, and privacy tools.

The core is a zero-dependency, multi-mode browser suite written in pure Python 3
and vanilla HTML/CSS/JS. The optional Chromium Edition embeds Qt WebEngine for
full modern web rendering.

## What's Included

1. **Web-Based Browser UI** (`python3 -m prism web`)
   - Multi-tab bar, incognito tabs (violet theme, in-memory SQLite + ephemeral cookies), navigation toolbar, omnibox with history/bookmark autocomplete, bookmarks bar
   - **Three render modes per tab**:
     - **Engine** — renders pages with Prizm's own from-scratch HTML/CSS/layout engine directly onto an HTML5 `<canvas>` with clickable links and hover tooltips
     - **Proxy** — loads real websites through the local ad/tracker-stripping HTTP proxy inside an iframe
     - **Sandbox** — live split HTML/CSS editor wired straight into `PrismEngine`
   - Full **DevTools Drawer** (`F12`): Elements + Computed Styles + Box Model diagram, Source, CSS Rules, Network/Blocked Requests, Layout Box Overlay + Display List, and interactive Console
   - Built-in interactive pages: New Tab (clock, greeting, background presets, pinned shortcuts, stats), Bookmarks, History, Downloads, Prizm Shield (ad/tracker blocker + custom rules + allowlist), Settings (dark/light themes + 6 accents), and Help

2. **From-Scratch Browser Engine** (`python3 -m prism engine <url>`)
   - `prism/core/html_parser.py` — custom HTML tokenizer, void/raw-text handling, auto-closing, entity decoding, DOM tree, selector queries
   - `prism/core/css_engine.py` — CSS parser, selectors (tag, `.class`, `#id`, `*`, `[attr]`, descendant, `>`, `+`, pseudo-classes), specificity cascade, shorthand expansion, inheritance, dark/light UA stylesheets
   - `prism/core/layout.py` — box model (`margin`, `border`, `padding`, `content`), word wrapping, alignment, lists, flex rows, widgets, image placeholders, link hit rects
   - `prism/core/painter.py` — multi-target painter exporting **DisplayList** (Canvas/Tkinter), **SVG**, and **ANSI/text** with numbered links

3. **Terminal / Text-Based Browser (TUI)** (`python3 -m prism tui [url]`)
   - Full interactive `curses` UI with tabs, incognito tabs, URL bar, back/forward/reload, numbered links, scrolling, bookmarks, history, downloads, ad-blocker toggle, raw HTML source view, engine inspector, dark/light theme, and help overlay (`?`)
   - Non-interactive dump mode: `python3 -m prism tui prism://engine-demo --dump`

4. **Desktop Browser App Launcher** (`python3 -m prism desktop`)
   - Auto-detects the best backend on your machine:
     1. Native **PyQt6 / PySide6 WebEngine** (Chromium-based)
     2. Native **Tkinter Canvas** powered by `PrismEngine`
     3. Standalone **Firefox / Chromium / Chrome app window**
     4. Clear headless guidance if `$DISPLAY` is unset

## Quick Start

```bash
# 1. Launch the Web Browser UI (default)
python3 -m prism web --port 8765

# Launch Prizm in your installed Firefox (the real Gecko browser engine)
python3 -m prism firefox

# Launch the fully branded Chromium/WebEngine edition
python3 -m pip install -r requirements-desktop.txt
python3 -m prism chromium

# Build a portable Firefox ESR bundle
python3 -m prism firefox --pack
./firefox-fork/package-prebuilt.sh --download --channel esr

# 2. Launch the Terminal TUI browser
python3 -m prism tui prism://engine-demo

# 3. Inspect the from-scratch engine pipeline
python3 -m prism engine prism://engine-demo --dump summary
python3 -m prism engine prism://engine-demo --dump text
python3 -m prism engine prism://engine-demo --dump svg -o demo.svg
python3 -m prism engine prism://engine-demo --dump dom
python3 -m prism engine prism://engine-demo --dump css
python3 -m prism engine prism://engine-demo --dump layout

# 4. Launch Desktop Browser (or check detected backend)
python3 -m prism desktop --check
python3 -m prism desktop
```

## Features

- Multi-tab browsing + back/forward/reload/home
- Persistent SQLite bookmarks, history, downloads, settings, shortcuts, custom block rules & allowlist (`~/.prism-browser/profile.db`)
- True **Incognito / Private mode** (in-memory database + isolated cookie jar — leaves zero trace on disk)
- **Prizm Shield** ad & tracker blocker (domain/pattern/allow rules, cosmetic ad-banner hiding, UTM/fbclid tracking-param stripping)
- Download manager with progress status, file size, safe filename sanitization, and collision handling
- DevTools / View Source / Box Model visualizer
- Dark & Light themes, 6 accent colors, and customizable New Tab page

## Run Tests

```bash
python3 -m unittest discover -s tests -v
```

## Chromium Edition

The Chromium Edition is Prizm's own desktop browser interface rendered by the
embedded Chromium engine in Qt WebEngine. It does not open the stock Chrome or
Firefox UI. Version 1.1 refreshes the browser chrome and new-tab experience and
adds richer browser controls:

- Search and address suggestions from bookmarks and history; configurable
  search, home page, downloads folder, appearance, and privacy settings
- Pinned, duplicated, private, and recently closed tabs, plus popup links in
  new tabs
- In-page find, per-tab zoom, fullscreen, DevTools, and browser keyboard
  shortcuts
- Searchable bookmarks and history, download progress and file management,
  connection details, and per-site Shield allowlisting
- One-step clearing of history, cookies, cache, and Shield activity
- A polished Prizm start page with live clock, shortcuts, privacy stats, and
  integrated search

Incognito tabs use a separate off-the-record Chromium profile and private
in-memory Shield logs; they do not add browsing or download history to the
persistent profile. Files explicitly downloaded in a private tab are still
saved to the configured downloads folder. Install the optional desktop
dependencies and launch it:

```bash
python3 -m pip install -r requirements-desktop.txt
python3 -m prism chromium
python3 -m prism chromium https://example.com
python3 -m prism chromium --check
```

This edition requires a graphical desktop session and uses a persistent
Chromium profile with Prizm Shield settings. Standalone Linux and Windows
Chromium executables are published with
[Prizm Browser 1.1](https://github.com/Usuzus/prism-browser/releases/tag/v1.1.0).
The 1.1 release focuses on Chromium; the earlier Firefox/Gecko downloads remain
available in [Prizm Browser 1.0.0](https://github.com/Usuzus/prism-browser/releases/tag/v1.0.0).
They bundle the Chromium engine and do not require a separate Python install.
The Linux executable still requires a graphical session and the host's normal
Qt/X11 or Wayland runtime libraries.
On Linux, run `chmod +x prizm-browser-chromium-linux-x64.run` before launching
it. On Windows, run `prizm-browser-chromium-windows-x64.exe`.

## Firefox / Gecko Browser

The standalone Gecko path is a compiled Firefox source fork on Linux, with
Prizm native product metadata, icon assets, and About-page artwork compiled
into the browser. Windows currently remains a portable ESR repack with Prizm
identity and UI, not a source-compiled fork. Both platforms bundle the isolated
Prizm profile, policies, and Shield extension. See
[firefox-fork/README.md](firefox-fork/README.md) for build requirements,
source-build commands, Windows limitations, signing rules, and GitHub Actions
artifact instructions.
