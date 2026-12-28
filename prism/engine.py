"""Unified PrismEngine facade chaining Fetch -> AdBlock -> Parse -> Style -> Layout -> Paint."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

from prism.core.blocker import AdBlocker
from prism.core.css_engine import CSSRule, StyledNode, build_style_tree
from prism.core.fetcher import Fetcher, FetchResult
from prism.core.html_parser import DOMNode, parse_html
from prism.core.layout import LayoutBox, compute_layout
from prism.core.painter import DisplayCommand, build_display_list, render_svg, render_text
from prism.core.storage import ProfileStore


@dataclass
class EnginePage:
    url: str
    final_url: str
    title: str
    status: int
    content_type: str
    source_html: str
    sanitized_html: str
    dom: DOMNode
    styled_root: StyledNode
    layout_root: LayoutBox
    author_css_rules: list[CSSRule]
    display_list: list[DisplayCommand]
    style_map: dict[int, StyledNode]
    box_map: dict[int, LayoutBox]
    links: list[dict[str, str]] = field(default_factory=list)
    blocked_items: list[dict[str, str]] = field(default_factory=list)
    stripped_params: list[str] = field(default_factory=list)
    network_log: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    theme: str = "dark"
    error: str = ""

    def to_svg(self) -> str:
        bg = self._page_bg()
        return render_svg(self.layout_root, bg_color=bg)

    def to_text(self, width: int = 80, ansi: bool = False) -> tuple[str, list[dict[str, str]]]:
        return render_text(self.dom, width=width, ansi=ansi)

    def _page_bg(self) -> str:
        body = self.dom.query_selector("body")
        if body and body.node_id in self.style_map:
            bg = self.style_map[body.node_id].get("background-color", "")
            if bg and bg != "transparent":
                return bg
        return "#0f172a" if self.theme == "dark" else "#f8fafc"

    def inspect_node(self, node_id: int) -> dict[str, Any] | None:
        styled = self.style_map.get(node_id)
        if not styled:
            return None
        box = self.box_map.get(node_id)
        return {
            "node_id": node_id,
            "tag": styled.node.tag,
            "attrs": dict(styled.node.attrs),
            "styles": dict(styled.styles),
            "matched_rules": styled.matched_rules,
            "box": {
                "content": box.content.to_dict(),
                "padding": box.padding.to_dict(),
                "border": box.border.to_dict(),
                "margin": box.margin.to_dict(),
                "border_box": box.border_box.to_dict(),
            }
            if box
            else None,
        }

    def to_api_dict(self, include_svg: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "url": self.url,
            "final_url": self.final_url,
            "title": self.title,
            "status": self.status,
            "content_type": self.content_type,
            "error": self.error,
            "theme": self.theme,
            "bg_color": self._page_bg(),
            "viewport": {
                "width": round(self.layout_root.content.width, 1),
                "height": round(self.layout_root.content.height, 1),
            },
            "source_html": self.source_html,
            "headers": self.headers,
            "dom": self.dom.to_dict(max_depth=20),
            "layout": self.layout_root.to_dict(max_depth=16),
            "display_list": [c.to_dict() for c in self.display_list],
            "css_rules": [r.to_dict() for r in self.author_css_rules],
            "node_styles": {
                str(nid): {
                    "tag": st.node.tag,
                    "styles": dict(st.styles),
                    "matched_rules": st.matched_rules,
                    "box": {
                        "content": self.box_map[nid].content.to_dict(),
                        "padding": self.box_map[nid].padding.to_dict(),
                        "border": self.box_map[nid].border.to_dict(),
                        "margin": self.box_map[nid].margin.to_dict(),
                        "border_box": self.box_map[nid].border_box.to_dict(),
                    }
                    if nid in self.box_map
                    else None,
                }
                for nid, st in self.style_map.items()
                if st.node.node_type == "element"
            },
            "links": self.links,
            "blocked_items": self.blocked_items,
            "stripped_params": self.stripped_params,
            "network_log": self.network_log,
            "warnings": self.warnings,
            "timings_ms": self.timings_ms,
            "stats": {
                "elements": self.dom.element_count(),
                "css_rules": len(self.author_css_rules),
                "display_commands": len(self.display_list),
                "links": len(self.links),
                "blocked": len(self.blocked_items),
            },
        }
        if include_svg:
            payload["svg"] = self.to_svg()
        return payload


class PrismEngine:
    """Full from-scratch browser engine combining networking, blocking, parsing, styling, layout, and painting."""

    def __init__(
        self,
        store: ProfileStore | None = None,
        blocker: AdBlocker | None = None,
        incognito: bool = False,
    ) -> None:
        self.store = store or ProfileStore(incognito=incognito)
        self.blocker = blocker or AdBlocker(self.store)
        self.fetcher = Fetcher(self.store, self.blocker)

    def load(
        self,
        url: str,
        viewport_width: float = 820.0,
        theme: str | None = None,
        record_history: bool = False,
        fetch_external_css: bool = True,
    ) -> EnginePage:
        resolved_theme = theme or str(self.store.get_setting("theme", "dark"))
        fetch_res: FetchResult = self.fetcher.fetch(url)
        html_src = fetch_res.text
        if "text/plain" in fetch_res.content_type and not html_src.lstrip().startswith("<"):
            import html as html_mod

            html_src = f"<!DOCTYPE html><html><head><title>{html_mod.escape(fetch_res.final_url)}</title></head><body><pre>{html_mod.escape(html_src)}</pre></body></html>"
        page = self.render_html(
            html_src,
            base_url=fetch_res.final_url,
            viewport_width=viewport_width,
            theme=resolved_theme,
            fetch_external_css=fetch_external_css and not fetch_res.is_internal and fetch_res.final_url.startswith(("http://", "https://")),
            status=fetch_res.status,
            content_type=fetch_res.content_type,
            headers=fetch_res.headers,
            fetch_ms=fetch_res.elapsed_ms,
            network_log=list(fetch_res.network_log),
            stripped_params=list(fetch_res.stripped_params),
            error=fetch_res.error,
        )
        page.url = url
        if fetch_res.blocked_rule:
            page.blocked_items.insert(
                0,
                {
                    "url": fetch_res.final_url,
                    "host": urlparse(fetch_res.final_url).hostname or "",
                    "rule": fetch_res.blocked_rule,
                    "type": "document",
                },
            )
        if record_history and not fetch_res.error and not page.final_url.startswith("data:"):
            self.store.record_history(
                title=page.title or page.final_url,
                url=page.final_url,
                mode="engine",
                blocked_count=len(page.blocked_items),
            )
        return page

    def render_html(
        self,
        html: str,
        base_url: str = "prism://sandbox",
        viewport_width: float = 820.0,
        theme: str = "dark",
        fetch_external_css: bool = False,
        status: int = 200,
        content_type: str = "text/html",
        headers: dict[str, str] | None = None,
        fetch_ms: float = 0.0,
        network_log: list[dict[str, Any]] | None = None,
        stripped_params: list[str] | None = None,
        error: str = "",
    ) -> EnginePage:
        page_host = (urlparse(base_url).hostname or "").lower()
        net_log = list(network_log or [])

        # 1. Ad & tracker sanitization
        t_block = time.perf_counter()
        sanitized, blocked_items = self.blocker.sanitize_html(html, base_url, page_host=page_host)
        for item in blocked_items:
            net_log.append(
                {
                    "url": item["url"],
                    "type": item["type"],
                    "status": 0,
                    "blocked": True,
                    "rule": item["rule"],
                    "size": 0,
                    "elapsed_ms": 0.0,
                }
            )
        block_ms = (time.perf_counter() - t_block) * 1000

        # 2. Parse HTML -> DOM
        t_parse = time.perf_counter()
        dom, warnings = parse_html(sanitized)
        parse_ms = (time.perf_counter() - t_parse) * 1000

        # 3. Collect <style> and optional external stylesheets
        css_sheets = dom.extract_styles()
        if fetch_external_css:
            for href in dom.extract_linked_stylesheets()[:5]:
                css_url = urljoin(base_url, href)
                dec = self.blocker.should_block(css_url, page_host=page_host, resource_type="stylesheet", record=True)
                if dec.blocked:
                    blocked_items.append({"url": css_url, "host": dec.host, "rule": dec.rule, "type": "stylesheet"})
                    net_log.append({"url": css_url, "type": "stylesheet", "status": 0, "blocked": True, "rule": dec.rule, "size": 0, "elapsed_ms": 0.0})
                    continue
                res = self.fetcher.fetch(css_url, resource_type="stylesheet")
                net_log.extend(res.network_log)
                if res.status == 200 and res.text:
                    css_sheets.append(res.text)

        # 4. CSS cascade & style tree
        t_style = time.perf_counter()
        styled_root, author_rules, style_map = build_style_tree(dom, css_sheets, theme=theme)
        style_ms = (time.perf_counter() - t_style) * 1000

        # 5. Box-model layout
        t_layout = time.perf_counter()
        layout_root, box_map = compute_layout(styled_root, viewport_width=viewport_width)
        layout_ms = (time.perf_counter() - t_layout) * 1000

        # 6. Build display list
        t_paint = time.perf_counter()
        display_list = build_display_list(layout_root)
        paint_ms = (time.perf_counter() - t_paint) * 1000

        # Resolve links relative to base_url
        links = []
        for lk in dom.extract_links():
            raw_href = lk["href"]
            resolved = raw_href if raw_href.startswith(("prism://", "#", "data:", "file:")) else urljoin(base_url, raw_href)
            links.append({"href": resolved, "raw_href": raw_href, "text": lk["text"]})

        title = dom.get_title() or base_url
        return EnginePage(
            url=base_url,
            final_url=base_url,
            title=title,
            status=status,
            content_type=content_type,
            source_html=html,
            sanitized_html=sanitized,
            dom=dom,
            styled_root=styled_root,
            layout_root=layout_root,
            author_css_rules=author_rules,
            display_list=display_list,
            style_map=style_map,
            box_map=box_map,
            links=links,
            blocked_items=blocked_items,
            stripped_params=list(stripped_params or []),
            network_log=net_log,
            warnings=warnings,
            timings_ms={
                "fetch": round(fetch_ms, 2),
                "adblock": round(block_ms, 2),
                "parse": round(parse_ms, 2),
                "style": round(style_ms, 2),
                "layout": round(layout_ms, 2),
                "paint": round(paint_ms, 2),
                "total": round(fetch_ms + block_ms + parse_ms + style_ms + layout_ms + paint_ms, 2),
            },
            headers=dict(headers or {}),
            theme=theme,
            error=error,
        )
