"""From-scratch CSS parser, selector matcher, specificity cascade, and style resolver."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .html_parser import DOMNode

INHERITED_PROPERTIES: frozenset[str] = frozenset(
    {
        "color",
        "direction",
        "font-family",
        "font-size",
        "font-style",
        "font-weight",
        "letter-spacing",
        "line-height",
        "list-style-type",
        "text-align",
        "text-decoration",
        "white-space",
    }
)

NAMED_COLORS: dict[str, str] = {
    "black": "#000000", "white": "#ffffff", "red": "#ef4444", "green": "#22c55e",
    "blue": "#3b82f6", "yellow": "#eab308", "orange": "#f97316", "purple": "#a855f7",
    "pink": "#ec4899", "cyan": "#06b6d4", "gray": "#6b7280", "grey": "#6b7280",
    "darkgray": "#374151", "darkgrey": "#374151", "lightgray": "#d1d5db", "lightgrey": "#d1d5db",
    "navy": "#1e3a8a", "teal": "#14b8a6", "indigo": "#6366f1", "violet": "#8b5cf6",
    "crimson": "#dc2626", "gold": "#f59e0b", "silver": "#cbd5e1", "maroon": "#7f1d1d",
    "brown": "#92400e", "aqua": "#06b6d4", "lime": "#84cc16", "magenta": "#d946ef",
    "transparent": "transparent", "inherit": "inherit", "currentcolor": "inherit",
    "rebeccapurple": "#663399", "steelblue": "#4682b4", "slategray": "#64748b",
    "whitesmoke": "#f5f5f5", "ivory": "#fffff0", "coral": "#ff7f50", "salmon": "#fa8072",
}

DEFAULT_UA_CSS_LIGHT = """
html, body { display: block; margin: 0; padding: 0; font-family: system-ui, sans-serif; font-size: 15px; line-height: 1.5; color: #1e293b; background-color: #f8fafc; }
body { padding: 20px; }
head, title, meta, link, style, script, noscript, template { display: none; }
div, main, article, section, header, footer, nav, aside, figure, figcaption, form, fieldset, details, summary, address { display: block; }
center { display: block; text-align: center; }
nobr { display: inline; }
h1 { display: block; font-size: 28px; font-weight: bold; margin: 14px 0 8px 0; color: #0f172a; line-height: 1.25; }
h2 { display: block; font-size: 22px; font-weight: bold; margin: 14px 0 6px 0; color: #0f172a; line-height: 1.3; }
h3 { display: block; font-size: 18px; font-weight: bold; margin: 12px 0 6px 0; color: #1e293b; line-height: 1.35; }
h4, h5, h6 { display: block; font-size: 15px; font-weight: bold; margin: 10px 0 4px 0; color: #334155; }
p { display: block; margin: 8px 0; }
a { display: inline; color: #2563eb; text-decoration: underline; }
strong, b { display: inline; font-weight: bold; }
em, i { display: inline; font-style: italic; }
code, kbd, samp { display: inline; font-family: monospace; background-color: #e2e8f0; color: #0f172a; padding: 1px 4px; font-size: 13px; border-radius: 3px; }
pre { display: block; font-family: monospace; white-space: pre; background-color: #0f172a; color: #e2e8f0; padding: 12px 14px; margin: 10px 0; border-radius: 6px; font-size: 13px; }
blockquote { display: block; margin: 10px 0; padding: 8px 14px; border-left: 3px solid #6366f1; background-color: #eef2ff; color: #334155; }
ul, ol { display: block; margin: 8px 0; padding-left: 24px; }
ul { list-style-type: disc; }
ol { list-style-type: decimal; }
li { display: list-item; margin: 3px 0; }
hr { display: block; margin: 14px 0; border-top: 1px solid #cbd5e1; height: 1px; }
small { display: inline; font-size: 12px; color: #64748b; }
mark { display: inline; background-color: #fef08a; color: #0f172a; padding: 0 2px; }
table { display: block; margin: 10px 0; }
tr { display: flex; }
th { display: block; font-weight: bold; padding: 6px 10px; background-color: #e2e8f0; color: #0f172a; }
td { display: block; padding: 6px 10px; }
button { display: inline-block; padding: 6px 12px; background-color: #4f46e5; color: #ffffff; border-radius: 6px; font-weight: bold; margin: 2px; }
input { display: inline-block; padding: 5px 8px; background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 4px; margin: 2px; }
input[type="hidden"] { display: none; }
img { display: block; margin: 8px 0; }
"""

DEFAULT_UA_CSS_DARK = """
html, body { display: block; margin: 0; padding: 0; font-family: system-ui, sans-serif; font-size: 15px; line-height: 1.5; color: #e2e8f0; background-color: #0f172a; }
body { padding: 20px; }
head, title, meta, link, style, script, noscript, template { display: none; }
div, main, article, section, header, footer, nav, aside, figure, figcaption, form, fieldset, details, summary, address { display: block; }
center { display: block; text-align: center; }
nobr { display: inline; }
h1 { display: block; font-size: 28px; font-weight: bold; margin: 14px 0 8px 0; color: #f8fafc; line-height: 1.25; }
h2 { display: block; font-size: 22px; font-weight: bold; margin: 14px 0 6px 0; color: #f1f5f9; line-height: 1.3; }
h3 { display: block; font-size: 18px; font-weight: bold; margin: 12px 0 6px 0; color: #e2e8f0; line-height: 1.35; }
h4, h5, h6 { display: block; font-size: 15px; font-weight: bold; margin: 10px 0 4px 0; color: #cbd5e1; }
p { display: block; margin: 8px 0; }
a { display: inline; color: #60a5fa; text-decoration: underline; }
strong, b { display: inline; font-weight: bold; }
em, i { display: inline; font-style: italic; }
code, kbd, samp { display: inline; font-family: monospace; background-color: #1e293b; color: #93c5fd; padding: 1px 4px; font-size: 13px; border-radius: 3px; }
pre { display: block; font-family: monospace; white-space: pre; background-color: #020617; color: #cbd5e1; padding: 12px 14px; margin: 10px 0; border-radius: 6px; border: 1px solid #1e293b; font-size: 13px; }
blockquote { display: block; margin: 10px 0; padding: 8px 14px; border-left: 3px solid #818cf8; background-color: #1e1b4b; color: #e2e8f0; }
ul, ol { display: block; margin: 8px 0; padding-left: 24px; }
ul { list-style-type: disc; }
ol { list-style-type: decimal; }
li { display: list-item; margin: 3px 0; }
hr { display: block; margin: 14px 0; border-top: 1px solid #334155; height: 1px; }
small { display: inline; font-size: 12px; color: #94a3b8; }
mark { display: inline; background-color: #854d0e; color: #fef9c3; padding: 0 2px; }
table { display: block; margin: 10px 0; }
tr { display: flex; }
th { display: block; font-weight: bold; padding: 6px 10px; background-color: #1e293b; color: #f8fafc; }
td { display: block; padding: 6px 10px; }
button { display: inline-block; padding: 6px 12px; background-color: #6366f1; color: #ffffff; border-radius: 6px; font-weight: bold; margin: 2px; }
input { display: inline-block; padding: 5px 8px; background-color: #1e293b; color: #f1f5f9; border: 1px solid #334155; border-radius: 4px; margin: 2px; }
input[type="hidden"] { display: none; }
img { display: block; margin: 8px 0; }
"""


@dataclass
class CSSDeclaration:
    prop: str
    value: str
    important: bool = False


@dataclass
class CSSRule:
    selectors: list[str]
    declarations: list[CSSDeclaration]
    origin: str = "author"  # "ua", "author", "inline"
    order: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "selectors": list(self.selectors),
            "origin": self.origin,
            "declarations": [
                {"prop": d.prop, "value": d.value, "important": d.important}
                for d in self.declarations
            ],
        }


def strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css or "", flags=re.DOTALL)


def parse_declarations(block: str) -> list[CSSDeclaration]:
    decls: list[CSSDeclaration] = []
    for raw in block.split(";"):
        part = raw.strip()
        if not part or ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if not prop or not val:
            continue
        important = False
        if re.search(r"!important\s*$", val, re.IGNORECASE):
            important = True
            val = re.sub(r"\s*!important\s*$", "", val, flags=re.IGNORECASE).strip()
        decls.extend(_expand_shorthand(prop, val, important))
    return decls


def _split_box_values(val: str) -> tuple[str, str, str, str]:
    parts = [p for p in re.split(r"\s+", val.strip()) if p]
    if not parts:
        return ("0", "0", "0", "0")
    if len(parts) == 1:
        return (parts[0], parts[0], parts[0], parts[0])
    if len(parts) == 2:
        return (parts[0], parts[1], parts[0], parts[1])
    if len(parts) == 3:
        return (parts[0], parts[1], parts[2], parts[1])
    return (parts[0], parts[1], parts[2], parts[3])


def _expand_shorthand(prop: str, val: str, important: bool) -> list[CSSDeclaration]:
    if prop in {"margin", "padding"}:
        t, r, b, l = _split_box_values(val)
        return [
            CSSDeclaration(f"{prop}-top", t, important),
            CSSDeclaration(f"{prop}-right", r, important),
            CSSDeclaration(f"{prop}-bottom", b, important),
            CSSDeclaration(f"{prop}-left", l, important),
        ]
    if prop == "border":
        if val.lower() in {"none", "0"}:
            return [
                CSSDeclaration("border-top-width", "0", important),
                CSSDeclaration("border-right-width", "0", important),
                CSSDeclaration("border-bottom-width", "0", important),
                CSSDeclaration("border-left-width", "0", important),
                CSSDeclaration("border-color", "transparent", important),
            ]
        width, color = _parse_border_shorthand(val)
        return [
            CSSDeclaration("border-top-width", width, important),
            CSSDeclaration("border-right-width", width, important),
            CSSDeclaration("border-bottom-width", width, important),
            CSSDeclaration("border-left-width", width, important),
            CSSDeclaration("border-color", color, important),
        ]
    if prop in {"border-top", "border-right", "border-bottom", "border-left"}:
        if val.lower() in {"none", "0"}:
            return [CSSDeclaration(f"{prop}-width", "0", important)]
        width, color = _parse_border_shorthand(val)
        return [
            CSSDeclaration(f"{prop}-width", width, important),
            CSSDeclaration(f"{prop}-color", color, important),
        ]
    if prop == "background":
        # Grab first recognizable color token if present (ignore gradients cleanly)
        if "gradient(" in val.lower():
            m = re.search(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]+\)", val)
            return [CSSDeclaration("background-color", m.group(0) if m else "transparent", important)]
        return [CSSDeclaration("background-color", val.split()[0], important)]
    if prop == "list-style":
        return [CSSDeclaration("list-style-type", val.split()[0], important)]
    return [CSSDeclaration(prop, val, important)]


def _parse_border_shorthand(val: str) -> tuple[str, str]:
    tokens = val.split()
    width = "1px"
    color = "#64748b"
    for tok in tokens:
        low = tok.lower()
        if re.match(r"^\d+(\.\d+)?(px|em|rem|pt)?$", low):
            width = tok
        elif low not in {"solid", "dashed", "dotted", "double", "groove", "ridge", "inset", "outset"}:
            color = tok
    return width, color


def parse_css(source: str, origin: str = "author", start_order: int = 0) -> list[CSSRule]:
    """Parse a CSS stylesheet into CSSRule objects, skipping unsupported @rules gracefully."""
    css = strip_css_comments(source)
    rules: list[CSSRule] = []
    pos = 0
    length = len(css)
    order = start_order

    while pos < length:
        while pos < length and css[pos].isspace():
            pos += 1
        if pos >= length:
            break
        if css[pos] == "@":
            # Skip at-rule block (simple @media, @keyframes, @import)
            semi = css.find(";", pos)
            brace = css.find("{", pos)
            if semi != -1 and (brace == -1 or semi < brace):
                pos = semi + 1
                continue
            if brace == -1:
                break
            depth = 1
            cur = brace + 1
            while cur < length and depth > 0:
                if css[cur] == "{":
                    depth += 1
                elif css[cur] == "}":
                    depth -= 1
                cur += 1
            pos = cur
            continue

        brace = css.find("{", pos)
        if brace == -1:
            break
        selector_text = css[pos:brace].strip()
        end_brace = css.find("}", brace + 1)
        if end_brace == -1:
            break
        decl_text = css[brace + 1 : end_brace].strip()
        pos = end_brace + 1

        selectors = [s.strip() for s in selector_text.split(",") if s.strip()]
        decls = parse_declarations(decl_text)
        if selectors and decls:
            rules.append(CSSRule(selectors=selectors, declarations=decls, origin=origin, order=order))
            order += 1
    return rules


def _split_compound_selector(selector: str) -> list[tuple[str, str]]:
    """Split a selector string into [(combinator, simple_selector), ...]."""
    tokens = re.findall(r">|\+|[^\s>+]+", selector.strip())
    result: list[tuple[str, str]] = []
    comb = ""
    for tok in tokens:
        if tok in {">", "+"}:
            comb = tok
        else:
            result.append((comb if result else "", tok))
            comb = " "
    return result


def _matches_simple(el: DOMNode, simple: str) -> bool:
    if el.node_type != "element":
        return False
    s = simple.strip()
    if not s:
        return False
    if s == "*":
        return True

    # Extract pseudo-classes
    pseudos = re.findall(r":([a-zA-Z-]+)", s)
    s_no_pseudo = re.sub(r":[a-zA-Z-]+(?:\([^)]*\))?", "", s)
    # Extract attribute selectors
    attr_specs = re.findall(r"\[([^\]]+)\]", s_no_pseudo)
    s_core = re.sub(r"\[[^\]]+\]", "", s_no_pseudo)

    # Extract #ids and .classes and optional tag
    ids = re.findall(r"#([a-zA-Z0-9_-]+)", s_core)
    classes = re.findall(r"\.([a-zA-Z0-9_-]+)", s_core)
    tag_part = re.sub(r"[#.][a-zA-Z0-9_-]+", "", s_core).strip().lower()

    if tag_part and tag_part != "*" and el.tag != tag_part:
        return False
    for id_val in ids:
        if el.id != id_val:
            return False
    el_classes = el.classes
    for cls in classes:
        if cls not in el_classes:
            return False
    for spec in attr_specs:
        m = re.match(r'^([a-zA-Z0-9_-]+)(?:([*^$]?=)["\']?([^"\']*)["\']?)?$', spec.strip())
        if not m:
            return False
        name, op, target = m.groups()
        actual = el.get_attribute(name)
        if op is None:
            if name.lower() not in el.attrs:
                return False
        elif op == "=":
            if actual != target:
                return False
        elif op == "*=":
            if target not in actual:
                return False
        elif op == "^=":
            if not actual.startswith(target):
                return False
        elif op == "$=":
            if not actual.endswith(target):
                return False
    for pseudo in pseudos:
        p = pseudo.lower()
        if p == "root" and el.tag != "html":
            return False
        if p == "link" and not (el.tag == "a" and "href" in el.attrs):
            return False
        if p in {"hover", "active", "focus", "visited"}:
            return False
        if p == "first-child":
            siblings = [c for c in (el.parent.children if el.parent else []) if c.node_type == "element"]
            if not siblings or siblings[0] is not el:
                return False
        if p == "last-child":
            siblings = [c for c in (el.parent.children if el.parent else []) if c.node_type == "element"]
            if not siblings or siblings[-1] is not el:
                return False
    return True


def matches_selector(el: DOMNode, selector: str) -> bool:
    parts = _split_compound_selector(selector)
    if not parts:
        return False
    idx = len(parts) - 1
    _, simple = parts[idx]
    if not _matches_simple(el, simple):
        return False
    cur = el
    while idx > 0:
        comb, _ = parts[idx]
        idx -= 1
        _, target_simple = parts[idx]
        if comb == ">":
            parent = cur.parent
            if parent is None or parent.node_type != "element" or not _matches_simple(parent, target_simple):
                return False
            cur = parent
        elif comb == "+":
            if cur.parent is None:
                return False
            siblings = [c for c in cur.parent.children if c.node_type == "element"]
            pos = siblings.index(cur)
            if pos == 0 or not _matches_simple(siblings[pos - 1], target_simple):
                return False
            cur = siblings[pos - 1]
        else:
            anc = cur.parent
            found = None
            while anc is not None and anc.node_type == "element":
                if _matches_simple(anc, target_simple):
                    found = anc
                    break
                anc = anc.parent
            if found is None:
                return False
            cur = found
    return True


def matches_selector_list(el: DOMNode, selector_list: str) -> bool:
    return any(matches_selector(el, s.strip()) for s in selector_list.split(",") if s.strip())


def compute_specificity(selector: str, origin: str = "author") -> tuple[int, int, int, int]:
    origin_rank = 2 if origin == "inline" else (1 if origin == "author" else 0)
    ids = len(re.findall(r"#[a-zA-Z0-9_-]+", selector))
    classes = len(re.findall(r"\.[a-zA-Z0-9_-]+", selector))
    attrs = len(re.findall(r"\[[^\]]+\]", selector))
    pseudos = len(re.findall(r":[a-zA-Z-]+", selector))
    cleaned = re.sub(r"\[[^\]]+\]|:[a-zA-Z-]+(?:\([^)]*\))?|[#.][a-zA-Z0-9_-]+", " ", selector)
    tags = len([t for t in re.split(r"[\s>+]+", cleaned) if t and t != "*"])
    return (origin_rank, ids, classes + attrs + pseudos, tags)


def parse_color(raw: str, default: str = "#e2e8f0") -> str:
    if not raw:
        return default
    val = raw.strip().lower()
    if val in NAMED_COLORS:
        return NAMED_COLORS[val]
    if re.match(r"^#[0-9a-f]{3}$", val):
        return f"#{val[1]*2}{val[2]*2}{val[3]*2}"
    if re.match(r"^#[0-9a-f]{6}$", val):
        return val
    if re.match(r"^#[0-9a-f]{8}$", val):
        return val[:7]
    if val.startswith("rgb"):
        nums = re.findall(r"\d+(?:\.\d+)?", val)
        if len(nums) >= 3:
            r, g, b = [max(0, min(255, int(float(n)))) for n in nums[:3]]
            if len(nums) >= 4 and float(nums[3]) <= 0.05:
                return "transparent"
            return f"#{r:02x}{g:02x}{b:02x}"
    return default


def parse_length(raw: str | None, parent_font_size: float = 15.0, ref_width: float = 800.0, default: float = 0.0) -> float:
    if raw is None:
        return default
    s = str(raw).strip().lower()
    if not s or s == "auto" or s == "none":
        return default
    m = re.match(r"^(-?\d+(?:\.\d+)?)(px|em|rem|pt|%|vh|vw)?$", s)
    if not m:
        return default
    num = float(m.group(1))
    unit = m.group(2) or "px"
    if unit == "px":
        return num
    if unit == "em":
        return num * parent_font_size
    if unit == "rem":
        return num * 15.0
    if unit == "pt":
        return num * 1.333
    if unit == "%":
        return (num / 100.0) * ref_width
    if unit == "vw":
        return (num / 100.0) * ref_width
    if unit == "vh":
        return (num / 100.0) * 600.0
    return num


@dataclass
class StyledNode:
    node: DOMNode
    styles: dict[str, str] = field(default_factory=dict)
    matched_rules: list[dict[str, Any]] = field(default_factory=list)
    children: list["StyledNode"] = field(default_factory=list)

    def get(self, prop: str, default: str = "") -> str:
        return self.styles.get(prop, default)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node.node_id,
            "tag": self.node.tag,
            "styles": dict(self.styles),
            "matched_rules": self.matched_rules,
        }


def _color_luminance(hex_color: str) -> float | None:
    if not hex_color or not re.match(r"^#[0-9a-fA-F]{6}$", hex_color):
        return None
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _author_prefers_light_bg(doc: DOMNode, author_rules: list[CSSRule]) -> bool:
    bg_val = ""
    for rule in author_rules:
        if any(s.strip().lower() in {"body", "html", "html, body"} for s in rule.selectors):
            for d in rule.declarations:
                if d.prop == "background-color":
                    bg_val = d.value
    body = doc.query_selector("body")
    if body:
        inline = body.get_attribute("style")
        if inline:
            for d in parse_declarations(inline):
                if d.prop == "background-color":
                    bg_val = d.value
        elif body.get_attribute("bgcolor"):
            bg_val = body.get_attribute("bgcolor")
    parsed = parse_color(bg_val, "")
    lum = _color_luminance(parsed)
    return lum is not None and lum > 0.65


def build_style_tree(
    doc: DOMNode,
    author_css_list: list[str] | None = None,
    theme: str = "dark",
) -> tuple[StyledNode, list[CSSRule], dict[int, StyledNode]]:
    """Apply UA rules, author stylesheets, inline styles, and inheritance to the DOM."""
    author_rules_preview: list[CSSRule] = []
    for sheet in author_css_list or []:
        author_rules_preview.extend(parse_css(sheet, origin="author"))

    effective_theme = theme
    if theme == "dark" and _author_prefers_light_bg(doc, author_rules_preview):
        effective_theme = "light"

    ua_css = DEFAULT_UA_CSS_DARK if effective_theme == "dark" else DEFAULT_UA_CSS_LIGHT
    rules: list[CSSRule] = parse_css(ua_css, origin="ua", start_order=0)
    order = len(rules)
    author_rules: list[CSSRule] = []
    for sheet in author_css_list or []:
        parsed = parse_css(sheet, origin="author", start_order=order)
        author_rules.extend(parsed)
        order += len(parsed)
    rules.extend(author_rules)

    style_map: dict[int, StyledNode] = {}

    def _style_node(node: DOMNode, parent_styles: dict[str, str]) -> StyledNode:
        computed: dict[str, str] = {}
        matched_meta: list[dict[str, Any]] = []

        # Inherit eligible properties
        for prop in INHERITED_PROPERTIES:
            if prop in parent_styles:
                computed[prop] = parent_styles[prop]

        if node.node_type == "element":
            winners: dict[str, tuple[tuple[int, int, int, int, int, int], str]] = {}

            def _apply_decls(decls: list[CSSDeclaration], spec: tuple[int, int, int, int], rule_order: int, label: str, origin: str) -> None:
                matched_meta.append(
                    {
                        "selector": label,
                        "origin": origin,
                        "specificity": list(spec[1:]),
                        "declarations": {d.prop: d.value + (" !important" if d.important else "") for d in decls},
                    }
                )
                for d in decls:
                    key = (1 if d.important else 0, spec[0], spec[1], spec[2], spec[3], rule_order)
                    prev = winners.get(d.prop)
                    if prev is None or key >= prev[0]:
                        winners[d.prop] = (key, d.value)

            for rule in rules:
                best_spec = None
                best_sel = ""
                for sel in rule.selectors:
                    if matches_selector(node, sel):
                        spec = compute_specificity(sel, rule.origin)
                        if best_spec is None or spec > best_spec:
                            best_spec = spec
                            best_sel = sel
                if best_spec is not None:
                    _apply_decls(rule.declarations, best_spec, rule.order, best_sel, rule.origin)

            inline_attr = node.get_attribute("style").strip()
            if inline_attr:
                inline_decls = parse_declarations(inline_attr)
                if inline_decls:
                    _apply_decls(inline_decls, (2, 0, 0, 0), order + 100000, "style=\"...\"", "inline")

            for prop, (_, val) in winners.items():
                if val.lower() == "inherit":
                    if prop in parent_styles:
                        computed[prop] = parent_styles[prop]
                else:
                    computed[prop] = val

            # Normalize colors on key properties
            if "color" in computed:
                computed["color"] = parse_color(computed["color"], "#e2e8f0" if effective_theme == "dark" else "#1e293b")
            if "background-color" in computed:
                computed["background-color"] = parse_color(computed["background-color"], "transparent")
            if "border-color" in computed:
                computed["border-color"] = parse_color(computed["border-color"], "#475569")

        default_color = "#e2e8f0" if effective_theme == "dark" else "#1e293b"
        computed.setdefault("color", default_color)
        computed.setdefault("font-size", "15px")
        computed.setdefault("line-height", "1.5")

        styled = StyledNode(node=node, styles=computed, matched_rules=matched_meta)
        style_map[node.node_id] = styled

        for child in node.children:
            styled.children.append(_style_node(child, computed))
        return styled

    root = _style_node(doc, {})
    return root, author_rules, style_map
