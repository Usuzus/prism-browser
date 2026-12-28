"""Multi-target painter over LayoutBox trees: DisplayList, SVG, and ANSI/text."""

from __future__ import annotations

import html as html_mod
from dataclasses import dataclass
from typing import Any

from .css_engine import parse_length
from .layout import LayoutBox


@dataclass
class DisplayCommand:
    kind: str  # "rect", "border", "line", "text", "img", "link"
    data: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, **self.data}


def build_display_list(root: LayoutBox) -> list[DisplayCommand]:
    """Flatten a LayoutBox tree into painter commands for Canvas, Tkinter, or SVG."""
    cmds: list[DisplayCommand] = []

    def _visit(box: LayoutBox) -> None:
        st = box.styled
        bg = st.get("background-color", "transparent")
        border_color = st.get("border-color", "#475569")
        radius = parse_length(st.get("border-radius", "0"), 15.0, box.border_box.width, 0.0)
        bb = box.border_box

        if box.box_type in {"block", "flex", "list_item", "button", "input"}:
            if bg and bg != "transparent" and bb.width > 0 and bb.height > 0:
                cmds.append(
                    DisplayCommand(
                        "rect",
                        {
                            "x": round(bb.x, 1),
                            "y": round(bb.y, 1),
                            "w": round(bb.width, 1),
                            "h": round(bb.height, 1),
                            "fill": bg,
                            "radius": round(radius, 1),
                            "node_id": st.node.node_id,
                        },
                    )
                )
            for side, bw in (
                ("top", box.border.top),
                ("right", box.border.right),
                ("bottom", box.border.bottom),
                ("left", box.border.left),
            ):
                if bw > 0:
                    sc = st.get(f"border-{side}-color", border_color)
                    if sc == "transparent":
                        continue
                    if side == "top":
                        cmds.append(DisplayCommand("line", {"x1": bb.x, "y1": bb.y, "x2": bb.x + bb.width, "y2": bb.y, "color": sc, "width": bw}))
                    elif side == "bottom":
                        cmds.append(DisplayCommand("line", {"x1": bb.x, "y1": bb.y + bb.height, "x2": bb.x + bb.width, "y2": bb.y + bb.height, "color": sc, "width": bw}))
                    elif side == "left":
                        cmds.append(DisplayCommand("line", {"x1": bb.x, "y1": bb.y, "x2": bb.x, "y2": bb.y + bb.height, "color": sc, "width": bw}))
                    elif side == "right":
                        cmds.append(DisplayCommand("line", {"x1": bb.x + bb.width, "y1": bb.y, "x2": bb.x + bb.width, "y2": bb.y + bb.height, "color": sc, "width": bw}))

        if box.list_marker:
            fs = parse_length(st.get("font-size", "15px"), 15.0, 800.0, 15.0)
            cmds.append(
                DisplayCommand(
                    "text",
                    {
                        "x": round(box.content.x - 16, 1),
                        "y": round(box.content.y, 1),
                        "text": box.list_marker,
                        "color": st.get("color", "#e2e8f0"),
                        "font_size": round(fs, 1),
                        "font_weight": "bold",
                        "font_style": "normal",
                        "font_family": st.get("font-family", "system-ui"),
                        "underline": False,
                        "href": "",
                        "node_id": st.node.node_id,
                    },
                )
            )

        if box.box_type == "hr":
            sc = st.get("border-top-color", st.get("border-color", "#334155"))
            cmds.append(
                DisplayCommand(
                    "line",
                    {
                        "x1": round(box.content.x, 1),
                        "y1": round(box.content.y + 1, 1),
                        "x2": round(box.content.x + box.content.width, 1),
                        "y2": round(box.content.y + 1, 1),
                        "color": sc,
                        "width": 1.0,
                    },
                )
            )
        elif box.box_type == "img":
            cmds.append(
                DisplayCommand(
                    "img",
                    {
                        "x": round(box.content.x, 1),
                        "y": round(box.content.y, 1),
                        "w": round(box.content.width, 1),
                        "h": round(box.content.height, 1),
                        "alt": box.text or "Image",
                        "src": box.meta.get("src", ""),
                        "node_id": st.node.node_id,
                    },
                )
            )
        elif box.box_type in {"button", "input"}:
            fs = parse_length(st.get("font-size", "14px"), 14.0, 800.0, 14.0)
            cmds.append(
                DisplayCommand(
                    "text",
                    {
                        "x": round(box.content.x + 2, 1),
                        "y": round(box.content.y, 1),
                        "text": box.text,
                        "color": st.get("color", "#ffffff"),
                        "font_size": round(fs, 1),
                        "font_weight": st.get("font-weight", "normal"),
                        "font_style": "normal",
                        "font_family": st.get("font-family", "system-ui"),
                        "underline": False,
                        "href": "",
                        "node_id": st.node.node_id,
                    },
                )
            )
        elif box.box_type == "text" and box.text:
            fs = parse_length(st.get("font-size", "15px"), 15.0, 800.0, 15.0)
            cmds.append(
                DisplayCommand(
                    "text",
                    {
                        "x": round(box.content.x, 1),
                        "y": round(box.content.y, 1),
                        "w": round(box.content.width, 1),
                        "h": round(box.content.height, 1),
                        "text": box.text,
                        "color": st.get("color", "#e2e8f0"),
                        "font_size": round(fs, 1),
                        "font_weight": st.get("font-weight", "normal"),
                        "font_style": st.get("font-style", "normal"),
                        "font_family": st.get("font-family", "system-ui"),
                        "underline": "underline" in st.get("text-decoration", "").lower(),
                        "href": box.href,
                        "node_id": st.node.node_id,
                    },
                )
            )

        for child in box.children:
            _visit(child)

    _visit(root)
    return cmds


def render_svg(root: LayoutBox, bg_color: str = "#0f172a") -> str:
    """Render a LayoutBox tree's DisplayList as a crisp standalone SVG document."""
    cmds = build_display_list(root)
    width = max(400, int(root.content.width))
    height = max(240, int(root.content.height) + 20)
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="{html_mod.escape(bg_color)}"/>',
    ]
    for cmd in cmds:
        d = cmd.data
        if cmd.kind == "rect":
            r = d.get("radius", 0)
            parts.append(
                f'<rect x="{d["x"]}" y="{d["y"]}" width="{d["w"]}" height="{d["h"]}" rx="{r}" fill="{html_mod.escape(d["fill"])}"/>'
            )
        elif cmd.kind == "line":
            parts.append(
                f'<line x1="{d["x1"]}" y1="{d["y1"]}" x2="{d["x2"]}" y2="{d["y2"]}" stroke="{html_mod.escape(d["color"])}" stroke-width="{d["width"]}"/>'
            )
        elif cmd.kind == "img":
            parts.append(
                f'<rect x="{d["x"]}" y="{d["y"]}" width="{d["w"]}" height="{d["h"]}" rx="6" fill="#1e293b" stroke="#475569" stroke-dasharray="4 3"/>'
                f'<text x="{d["x"] + 12}" y="{d["y"] + 26}" fill="#94a3b8" font-family="sans-serif" font-size="13">🖼 {html_mod.escape(d["alt"])}</text>'
            )
        elif cmd.kind == "text":
            fw = "700" if str(d.get("font_weight", "")).lower() in {"bold", "700", "800", "600"} else "400"
            fst = "italic" if str(d.get("font_style", "")).lower() == "italic" else "normal"
            dec = ' text-decoration="underline"' if d.get("underline") else ""
            ff = "monospace" if "mono" in str(d.get("font_family", "")).lower() else "system-ui, -apple-system, sans-serif"
            y_base = d["y"] + d["font_size"] * 1.1
            esc = html_mod.escape(d["text"])
            parts.append(
                f'<text x="{d["x"]}" y="{round(y_base, 1)}" fill="{html_mod.escape(d["color"])}" '
                f'font-family="{ff}" font-size="{d["font_size"]}" font-weight="{fw}" font-style="{fst}"{dec}>{esc}</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def render_text(
    doc_node: Any,
    width: int = 80,
    ansi: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    """Render a DOMNode document into formatted terminal lines with numbered links."""
    lines: list[str] = []
    links: list[dict[str, str]] = []
    link_index_by_href: dict[str, int] = {}

    def _style(text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if ansi else text

    def _register_link(href: str, label: str) -> int:
        if href in link_index_by_href:
            return link_index_by_href[href]
        idx = len(links) + 1
        links.append({"index": str(idx), "href": href, "text": label or href})
        link_index_by_href[href] = idx
        return idx

    def _wrap(text: str, indent: str = "", max_w: int = width) -> list[str]:
        import textwrap

        avail = max(20, max_w - len(indent))
        wrapped = textwrap.wrap(text, width=avail, break_long_words=True) or [""]
        return [indent + ln for ln in wrapped]

    def _collect_inline(node: Any) -> str:
        if node.node_type == "text":
            return node.text
        if node.node_type != "element":
            return ""
        tag = node.tag
        if tag in {"script", "style", "head"}:
            return ""
        if tag == "br":
            return "\n"
        if tag == "img":
            alt = node.get_attribute("alt", "image")
            return f"[IMG: {alt}]"
        inner = "".join(_collect_inline(c) for c in node.children)
        if tag == "a":
            href = node.get_attribute("href").strip()
            clean = " ".join(inner.split())
            if href:
                idx = _register_link(href, clean)
                return _style(f"{clean or href}", "4;94") + _style(f"[{idx}]", "93")
            return clean
        if tag in {"strong", "b"}:
            return _style(inner, "1")
        if tag in {"em", "i"}:
            return _style(inner, "3")
        if tag == "code":
            return _style(f"`{inner}`", "96")
        if tag == "button":
            return _style(f"[ {inner.strip() or 'Button'} ]", "7")
        if tag == "input":
            val = node.get_attribute("value") or node.get_attribute("placeholder") or ""
            return _style(f"[____ {val} ____]", "90")
        return inner

    def _walk(node: Any, indent: str = "", list_prefix: str = "") -> None:
        if node.node_type == "comment":
            return
        if node.node_type == "text":
            txt = " ".join(node.text.split())
            if txt:
                lines.extend(_wrap(txt, indent))
            return
        tag = node.tag
        if tag in {"script", "style", "head", "meta", "link", "title"}:
            return
        if tag == "hr":
            lines.append(_style(indent + "─" * max(12, width - len(indent) - 2), "90"))
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            text = " ".join(node.inner_text().split())
            if not text:
                return
            if lines and lines[-1] != "":
                lines.append("")
            if tag == "h1":
                lines.append(_style(indent + text.upper(), "1;95"))
                lines.append(_style(indent + "═" * min(len(text), width - len(indent)), "95"))
            elif tag == "h2":
                lines.append(_style(indent + text, "1;94"))
                lines.append(_style(indent + "─" * min(len(text), width - len(indent)), "94"))
            else:
                lines.append(_style(indent + "▸ " + text, "1;96"))
            lines.append("")
            return
        if tag == "pre":
            raw = "".join(c.text for c in node.iter_nodes() if c.node_type == "text")
            lines.append(_style(indent + "┌" + "─" * max(10, width - len(indent) - 4), "90"))
            for rline in raw.splitlines():
                lines.append(_style(indent + "│ ", "90") + _style(rline, "96"))
            lines.append(_style(indent + "└" + "─" * max(10, width - len(indent) - 4), "90"))
            lines.append("")
            return
        if tag == "blockquote":
            inner = " ".join(_collect_inline(c) for c in node.children)
            inner = " ".join(inner.split())
            if inner:
                for wl in _wrap(inner, indent + "│ "):
                    lines.append(_style(wl, "3;92"))
                lines.append("")
            return
        if tag in {"ul", "ol"}:
            for idx, child in enumerate([c for c in node.children if c.node_type == "element" and c.tag == "li"], start=1):
                pfx = f"{idx}. " if tag == "ol" else "• "
                _walk(child, indent + "  ", list_prefix=pfx)
            lines.append("")
            return
        if tag == "li":
            text = " ".join("".join(_collect_inline(c) for c in node.children).split())
            if text:
                wrapped = _wrap(text, indent + " " * len(list_prefix))
                if wrapped:
                    wrapped[0] = indent + list_prefix + wrapped[0].lstrip()
                lines.extend(wrapped)
            return
        if tag == "tr":
            cells = [" ".join(c.inner_text().split()) for c in node.children if c.node_type == "element" and c.tag in {"th", "td"}]
            if cells:
                row = " | ".join(cells)
                is_head = any(c.tag == "th" for c in node.children if c.node_type == "element")
                lines.append(_style(indent + row, "1;97" if is_head else "0"))
            return
        if tag == "p":
            raw = "".join(_collect_inline(c) for c in node.children)
            for para in raw.split("\n"):
                clean = " ".join(para.split())
                if clean:
                    lines.extend(_wrap(clean, indent))
            lines.append("")
            return
        if tag == "img":
            alt = node.get_attribute("alt", "image")
            lines.append(_style(f"{indent}[🖼 Image: {alt}]", "93"))
            return

        # Container elements: check if all direct element children are inline
        block_tags = {
            "html", "body", "main", "header", "footer", "nav", "article", "section",
            "aside", "div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol",
            "li", "blockquote", "pre", "table", "tr", "hr", "form", "details",
        }
        has_block = any(c.node_type == "element" and c.tag in block_tags for c in node.children)
        if not has_block:
            raw = "".join(_collect_inline(c) for c in node.children)
            for para in raw.split("\n"):
                clean = " ".join(para.split())
                if clean:
                    lines.extend(_wrap(clean, indent))
            return

        for child in node.children:
            _walk(child, indent)

    _walk(doc_node)
    # Trim consecutive blank lines
    compact: list[str] = []
    for ln in lines:
        if ln == "" and (not compact or compact[-1] == ""):
            continue
        compact.append(ln)
    if links:
        compact.append("")
        compact.append(_style("─── Links ───", "90"))
        for lk in links:
            compact.append(_style(f"  [{lk['index']}]", "93") + f" {lk['text']}  " + _style(lk['href'], "90"))
    return "\n".join(compact), links
