"""From-scratch box model layout engine producing positioned LayoutBox trees."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .css_engine import StyledNode, parse_color, parse_length


@dataclass
class Rect:
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "width": round(self.width, 1),
            "height": round(self.height, 1),
        }


@dataclass
class EdgeSizes:
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    left: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "top": round(self.top, 1),
            "right": round(self.right, 1),
            "bottom": round(self.bottom, 1),
            "left": round(self.left, 1),
        }


@dataclass
class LayoutBox:
    box_type: str  # "document", "block", "flex", "inline", "text", "hr", "img", "input", "button", "list_item"
    styled: StyledNode
    content: Rect = field(default_factory=Rect)
    padding: EdgeSizes = field(default_factory=EdgeSizes)
    border: EdgeSizes = field(default_factory=EdgeSizes)
    margin: EdgeSizes = field(default_factory=EdgeSizes)
    text: str = ""
    href: str = ""
    list_marker: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    children: list["LayoutBox"] = field(default_factory=list)

    @property
    def padding_box(self) -> Rect:
        return Rect(
            x=self.content.x - self.padding.left,
            y=self.content.y - self.padding.top,
            width=self.content.width + self.padding.left + self.padding.right,
            height=self.content.height + self.padding.top + self.padding.bottom,
        )

    @property
    def border_box(self) -> Rect:
        p = self.padding_box
        return Rect(
            x=p.x - self.border.left,
            y=p.y - self.border.top,
            width=p.width + self.border.left + self.border.right,
            height=p.height + self.border.top + self.border.bottom,
        )

    @property
    def margin_box(self) -> Rect:
        b = self.border_box
        return Rect(
            x=b.x - self.margin.left,
            y=b.y - self.margin.top,
            width=b.width + self.margin.left + self.margin.right,
            height=b.height + self.margin.top + self.margin.bottom,
        )

    def to_dict(self, max_depth: int = 20, _depth: int = 0) -> dict[str, Any]:
        if _depth > max_depth:
            return {"box_type": self.box_type, "truncated": True}
        out: dict[str, Any] = {
            "box_type": self.box_type,
            "node_id": self.styled.node.node_id,
            "tag": self.styled.node.tag,
            "content": self.content.to_dict(),
            "border_box": self.border_box.to_dict(),
            "padding": self.padding.to_dict(),
            "border": self.border.to_dict(),
            "margin": self.margin.to_dict(),
        }
        if self.text:
            out["text"] = self.text
        if self.href:
            out["href"] = self.href
        if self.list_marker:
            out["list_marker"] = self.list_marker
        if self.children:
            out["children"] = [c.to_dict(max_depth, _depth + 1) for c in self.children]
        return out


def _char_width(font_size: float, font_family: str = "") -> float:
    if "mono" in font_family.lower() or "courier" in font_family.lower() or "consolas" in font_family.lower():
        return font_size * 0.60
    return font_size * 0.54


def _line_height(styled: StyledNode, font_size: float) -> float:
    raw = styled.get("line-height", "1.5").strip().lower()
    if raw == "normal":
        return font_size * 1.4
    try:
        num = float(raw)
        return font_size * num
    except ValueError:
        return max(font_size * 1.15, parse_length(raw, font_size, default=font_size * 1.5))


def _edge_sizes(styled: StyledNode, prefix: str, font_size: float, ref_width: float) -> EdgeSizes:
    suffix = "-width" if prefix == "border" else ""
    return EdgeSizes(
        top=max(0.0, parse_length(styled.get(f"{prefix}-top{suffix}"), font_size, ref_width, 0.0)),
        right=max(0.0, parse_length(styled.get(f"{prefix}-right{suffix}"), font_size, ref_width, 0.0)),
        bottom=max(0.0, parse_length(styled.get(f"{prefix}-bottom{suffix}"), font_size, ref_width, 0.0)),
        left=max(0.0, parse_length(styled.get(f"{prefix}-left{suffix}"), font_size, ref_width, 0.0)),
    )


def _wrap_text(text: str, max_width: float, font_size: float, font_family: str, preformatted: bool) -> list[str]:
    cw = max(4.0, _char_width(font_size, font_family))
    max_chars = max(8, int(max_width / cw))
    if preformatted:
        out: list[str] = []
        for raw_line in text.splitlines() or [""]:
            if len(raw_line) <= max_chars:
                out.append(raw_line)
            else:
                for i in range(0, len(raw_line), max_chars):
                    out.append(raw_line[i : i + max_chars])
        return out
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        if len(cur) + 1 + len(word) <= max_chars:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def _collect_inline_runs(styled: StyledNode, current_href: str = "") -> list[tuple[StyledNode, str, str]]:
    """Flatten contiguous inline descendants into (styled, text, href) runs."""
    runs: list[tuple[StyledNode, str, str]] = []
    node = styled.node
    if node.node_type == "text":
        runs.append((styled, node.text, current_href))
        return runs
    if node.node_type != "element":
        return runs
    if styled.get("display") == "none":
        return runs
    href = node.get_attribute("href") if node.tag == "a" else current_href
    if node.tag == "br":
        runs.append((styled, "\n", href))
        return runs
    for child in styled.children:
        runs.extend(_collect_inline_runs(child, href))
    return runs


def _has_block_children(styled: StyledNode) -> bool:
    for child in styled.children:
        if child.node.node_type == "element":
            disp = child.get("display", "inline")
            if disp in {"block", "flex", "list-item", "grid"} or child.node.tag in {"hr", "img"}:
                return True
    return False


def compute_layout(styled_root: StyledNode, viewport_width: float = 820.0) -> tuple[LayoutBox, dict[int, LayoutBox]]:
    """Lay out a StyledNode tree into positioned LayoutBox rectangles."""
    box_map: dict[int, LayoutBox] = {}
    root = LayoutBox(
        box_type="document",
        styled=styled_root,
        content=Rect(x=0.0, y=0.0, width=viewport_width, height=0.0),
    )

    def _layout_children_into(
        parent_styled: StyledNode,
        parent_box: LayoutBox,
        start_x: float,
        start_y: float,
        avail_width: float,
        inherited_href: str = "",
    ) -> float:
        cur_y = start_y
        ol_counter = 0
        pending_inline: list[tuple[StyledNode, str, str]] = []

        def _flush_inline() -> None:
            nonlocal cur_y, pending_inline
            if not pending_inline:
                return
            pre = parent_styled.get("white-space", "").lower().startswith("pre")
            align = parent_styled.get("text-align", "left").lower()
            font_size = max(10.0, parse_length(parent_styled.get("font-size", "15px"), 15.0, avail_width, 15.0))
            lh = _line_height(parent_styled, font_size)

            # Build line-wrapped inline boxes
            line_boxes: list[LayoutBox] = []
            line_x = start_x
            line_h = lh

            def _commit_line() -> None:
                nonlocal cur_y, line_x, line_h, line_boxes
                if not line_boxes:
                    return
                used_w = max(0.0, line_x - start_x)
                # Detect RTL direction (explicit dir="rtl", CSS direction: rtl, or Arabic/Hebrew codepoints)
                is_rtl = (
                    parent_styled.get("direction", "").lower() == "rtl"
                    or parent_styled.node.get_attribute("dir").lower() == "rtl"
                    or any(re.search(r"[\u0590-\u08FF]", lb.text) for lb in line_boxes)
                )
                if is_rtl and len(line_boxes) > 1:
                    rx = start_x
                    gap = 6.0
                    for lb in reversed(line_boxes):
                        lb.content.x = rx
                        rx += lb.content.width + gap
                    used_w = max(0.0, rx - start_x - gap)
                dx = 0.0
                if align == "center":
                    dx = max(0.0, (avail_width - used_w) / 2.0)
                elif align == "right" or (is_rtl and align == "left"):
                    dx = max(0.0, avail_width - used_w)
                for lb in line_boxes:
                    lb.content.x += dx
                    parent_box.children.append(lb)
                cur_y += line_h
                line_boxes = []
                line_x = start_x
                line_h = lh

            for run_styled, raw_text, run_href in pending_inline:
                if raw_text == "\n":
                    if not line_boxes:
                        cur_y += lh
                    else:
                        _commit_line()
                    continue
                r_fs = max(10.0, parse_length(run_styled.get("font-size", f"{font_size}px"), font_size, avail_width, font_size))
                r_ff = run_styled.get("font-family", "")
                r_lh = max(lh, _line_height(run_styled, r_fs))
                cw = _char_width(r_fs, r_ff)

                if pre:
                    parts = raw_text.split("\n")
                    for pi, part in enumerate(parts):
                        if part:
                            w = len(part) * cw
                            tb = LayoutBox(
                                box_type="text",
                                styled=run_styled,
                                content=Rect(x=line_x, y=cur_y, width=w, height=r_lh),
                                text=part,
                                href=run_href,
                            )
                            line_boxes.append(tb)
                            line_x += w
                            line_h = max(line_h, r_lh)
                        if pi < len(parts) - 1:
                            _commit_line()
                    continue

                collapsed = re.sub(r"\s+", " ", raw_text)
                if not collapsed:
                    continue
                if not line_boxes:
                    collapsed = collapsed.lstrip()
                if not collapsed:
                    continue

                # Split preserving leading/trailing spaces between tokens
                tokens = re.findall(r"\S+|\s+", collapsed)
                for tok in tokens:
                    if tok.isspace():
                        if line_boxes and line_x + cw <= start_x + avail_width:
                            line_x += cw
                        continue
                    tok_w = len(tok) * cw
                    if line_boxes and line_x + tok_w > start_x + avail_width:
                        _commit_line()
                    tb = LayoutBox(
                        box_type="text",
                        styled=run_styled,
                        content=Rect(x=line_x, y=cur_y, width=tok_w, height=r_lh),
                        text=tok,
                        href=run_href,
                    )
                    line_boxes.append(tb)
                    line_x += tok_w
                    line_h = max(line_h, r_lh)

            _commit_line()
            pending_inline = []

        for child in parent_styled.children:
            node = child.node
            if node.node_type == "comment":
                continue
            if node.node_type == "text":
                # Ignore whitespace-only text nodes directly between block elements (e.g. between <head> and <body>)
                if not node.text.strip() and not pending_inline and not parent_styled.get("white-space", "").lower().startswith("pre"):
                    continue
                pending_inline.append((child, node.text, inherited_href))
                continue
            if node.node_type != "element":
                continue
            disp = child.get("display", "inline").lower()
            if disp == "none":
                continue

            if node.tag in {"hr", "img"}:
                _flush_inline()
                box = _layout_special(child, start_x, cur_y, avail_width)
                parent_box.children.append(box)
                box_map[node.node_id] = box
                cur_y = box.margin_box.y + box.margin_box.height
                continue

            if node.tag in {"button", "input"}:
                if node.tag == "input" and node.get_attribute("type").lower() == "hidden":
                    continue
                _flush_inline()
                box = _layout_widget(child, start_x, cur_y, avail_width)
                parent_box.children.append(box)
                box_map[node.node_id] = box
                cur_y = box.margin_box.y + box.margin_box.height
                continue

            is_block = disp in {"block", "flex", "list-item", "grid"} or _has_block_children(child)
            if is_block:
                _flush_inline()
                marker = ""
                if disp == "list-item" or node.tag == "li":
                    list_type = parent_styled.get("list-style-type", "disc").lower()
                    if parent_styled.node.tag == "ol" or list_type == "decimal":
                        ol_counter += 1
                        marker = f"{ol_counter}."
                    elif list_type != "none":
                        marker = "•"
                box = _layout_block(child, start_x, cur_y, avail_width, marker=marker, inherited_href=inherited_href)
                parent_box.children.append(box)
                box_map[node.node_id] = box
                cur_y = box.margin_box.y + box.margin_box.height
            else:
                runs = _collect_inline_runs(child, inherited_href)
                pending_inline.extend(runs)

        _flush_inline()
        return cur_y

    def _layout_special(styled: StyledNode, x: float, y: float, avail_width: float) -> LayoutBox:
        node = styled.node
        fs = parse_length(styled.get("font-size", "15px"), 15.0, avail_width, 15.0)
        margin = _edge_sizes(styled, "margin", fs, avail_width)
        padding = _edge_sizes(styled, "padding", fs, avail_width)
        border = _edge_sizes(styled, "border", fs, avail_width)
        if node.tag == "hr":
            box = LayoutBox(
                box_type="hr",
                styled=styled,
                content=Rect(x=x + margin.left, y=y + margin.top, width=max(10.0, avail_width - margin.left - margin.right), height=2.0),
                margin=margin,
                border=border,
            )
            return box
        # img placeholder
        alt = node.get_attribute("alt", "Image")
        src = node.get_attribute("src", "")
        w = parse_length(styled.get("width") or node.get_attribute("width"), fs, avail_width, min(360.0, avail_width))
        h = parse_length(styled.get("height") or node.get_attribute("height"), fs, avail_width, 120.0)
        box = LayoutBox(
            box_type="img",
            styled=styled,
            content=Rect(x=x + margin.left + border.left + padding.left, y=y + margin.top + border.top + padding.top, width=max(60.0, w), height=max(40.0, h)),
            padding=padding,
            border=border,
            margin=margin,
            text=alt,
            meta={"src": src, "alt": alt},
        )
        return box

    def _layout_widget(styled: StyledNode, x: float, y: float, avail_width: float) -> LayoutBox:
        node = styled.node
        fs = parse_length(styled.get("font-size", "14px"), 14.0, avail_width, 14.0)
        margin = _edge_sizes(styled, "margin", fs, avail_width)
        padding = _edge_sizes(styled, "padding", fs, avail_width)
        border = _edge_sizes(styled, "border", fs, avail_width)
        label = node.inner_text() if node.tag == "button" else (node.get_attribute("value") or node.get_attribute("placeholder") or "input")
        cw = _char_width(fs, styled.get("font-family", ""))
        content_w = min(avail_width - 24, max(80.0, len(label) * cw + 16.0))
        content_h = fs * 1.4
        return LayoutBox(
            box_type=node.tag,
            styled=styled,
            content=Rect(
                x=x + margin.left + border.left + padding.left,
                y=y + margin.top + border.top + padding.top,
                width=content_w,
                height=content_h,
            ),
            padding=padding,
            border=border,
            margin=margin,
            text=label,
        )

    def _layout_block(
        styled: StyledNode,
        avail_x: float,
        avail_y: float,
        avail_width: float,
        marker: str = "",
        inherited_href: str = "",
    ) -> LayoutBox:
        fs = max(10.0, parse_length(styled.get("font-size", "15px"), 15.0, avail_width, 15.0))
        margin = _edge_sizes(styled, "margin", fs, avail_width)
        padding = _edge_sizes(styled, "padding", fs, avail_width)
        border = _edge_sizes(styled, "border", fs, avail_width)

        raw_w = styled.get("width", "").strip().lower()
        max_w_raw = styled.get("max-width", "").strip().lower()
        horiz_chrome = margin.left + margin.right + border.left + border.right + padding.left + padding.right

        if raw_w and raw_w != "auto":
            content_w = max(40.0, min(avail_width - horiz_chrome, parse_length(raw_w, fs, avail_width, avail_width)))
        else:
            content_w = max(40.0, avail_width - horiz_chrome)

        if max_w_raw and max_w_raw != "none":
            mw = parse_length(max_w_raw, fs, avail_width, content_w)
            content_w = min(content_w, max(40.0, mw))

        # Horizontal centering when margin-left/right are auto
        offset_x = avail_x
        if styled.get("margin-left", "").strip().lower() == "auto" and styled.get("margin-right", "").strip().lower() == "auto":
            total_w = content_w + border.left + border.right + padding.left + padding.right
            offset_x = avail_x + max(0.0, (avail_width - total_w) / 2.0)

        content_x = offset_x + margin.left + border.left + padding.left
        content_y = avail_y + margin.top + border.top + padding.top

        disp = styled.get("display", "block").lower()
        box = LayoutBox(
            box_type="flex" if disp == "flex" else ("list_item" if marker else "block"),
            styled=styled,
            content=Rect(x=content_x, y=content_y, width=content_w, height=0.0),
            padding=padding,
            border=border,
            margin=margin,
            list_marker=marker,
        )

        href = styled.node.get_attribute("href") if styled.node.tag == "a" else inherited_href
        if disp == "flex":
            child_els = [c for c in styled.children if c.node.node_type == "element" and c.get("display") != "none"]
            if child_els:
                gap = max(0.0, parse_length(styled.get("gap", "8px"), fs, content_w, 8.0))
                col_w = max(40.0, (content_w - gap * (len(child_els) - 1)) / len(child_els))
                max_h = 0.0
                for idx, cel in enumerate(child_els):
                    cx = content_x + idx * (col_w + gap)
                    cb = _layout_block(cel, cx, content_y, col_w, inherited_href=href)
                    box.children.append(cb)
                    box_map[cel.node.node_id] = cb
                    max_h = max(max_h, cb.margin_box.height)
                end_y = content_y + max_h
            else:
                end_y = _layout_children_into(styled, box, content_x, content_y, content_w, inherited_href=href)
        else:
            end_y = _layout_children_into(styled, box, content_x, content_y, content_w, inherited_href=href)

        explicit_h = parse_length(styled.get("height"), fs, 600.0, 0.0)
        min_h = parse_length(styled.get("min-height"), fs, 600.0, 0.0)
        box.content.height = max(end_y - content_y, explicit_h, min_h)
        return box

    # Find body if present for cleaner document metrics
    end_y = _layout_children_into(styled_root, root, 0.0, 0.0, viewport_width)
    root.content.height = max(end_y, 200.0)
    return root, box_map
