"""From-scratch HTML tokenizer, DOM tree builder, and selector query helpers."""

from __future__ import annotations

import html as html_mod
import re
from dataclasses import dataclass, field
from typing import Any, Iterator

VOID_ELEMENTS: frozenset[str] = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)

RAW_TEXT_ELEMENTS: frozenset[str] = frozenset({"script", "style", "textarea", "title"})

AUTO_CLOSE_TAGS: dict[str, frozenset[str]] = {
    "p": frozenset({
        "address", "article", "aside", "blockquote", "div", "dl", "fieldset",
        "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "hr", "main", "nav", "ol", "p", "pre", "section", "table", "ul",
    }),
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "td": frozenset({"td", "th", "tr"}),
    "th": frozenset({"td", "th", "tr"}),
    "tr": frozenset({"tr"}),
    "option": frozenset({"option", "optgroup"}),
    "thead": frozenset({"tbody", "tfoot"}),
    "tbody": frozenset({"tbody", "tfoot"}),
}

BLOCK_ELEMENTS: frozenset[str] = frozenset(
    {
        "html", "body", "main", "header", "footer", "nav", "article", "section",
        "aside", "div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol",
        "li", "dl", "dt", "dd", "blockquote", "pre", "figure", "figcaption",
        "form", "fieldset", "table", "thead", "tbody", "tfoot", "tr", "hr",
        "address", "details", "summary", "dialog",
    }
)


@dataclass
class Token:
    kind: str  # "doctype", "comment", "start", "end", "text"
    data: str = ""
    tag: str = ""
    attrs: dict[str, str] = field(default_factory=dict)
    self_closing: bool = False


class HTMLTokenizer:
    """Character-level HTML5-inspired tokenizer written from scratch."""

    def __init__(self, source: str) -> None:
        self.src = source or ""
        self.pos = 0
        self.length = len(self.src)

    def _peek(self, n: int = 1) -> str:
        return self.src[self.pos : self.pos + n]

    def _startswith_ci(self, prefix: str) -> bool:
        return self.src[self.pos : self.pos + len(prefix)].lower() == prefix.lower()

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []
        while self.pos < self.length:
            if self.src[self.pos] == "<":
                if self.src.startswith("<!--", self.pos):
                    tokens.append(self._read_comment())
                elif self._startswith_ci("<!doctype"):
                    tokens.append(self._read_doctype())
                elif self._peek(2) == "</":
                    tok = self._read_end_tag()
                    if tok:
                        tokens.append(tok)
                elif self.pos + 1 < self.length and (self.src[self.pos + 1].isalpha() or self.src[self.pos + 1] == "!"):
                    tok = self._read_start_tag()
                    if tok:
                        tokens.append(tok)
                        if tok.kind == "start" and tok.tag in RAW_TEXT_ELEMENTS and not tok.self_closing:
                            raw = self._read_raw_text(tok.tag)
                            if raw:
                                tokens.append(Token(kind="text", data=raw))
                            if self._startswith_ci(f"</{tok.tag}"):
                                end_tok = self._read_end_tag()
                                if end_tok:
                                    tokens.append(end_tok)
                else:
                    tokens.append(Token(kind="text", data="<"))
                    self.pos += 1
            else:
                next_lt = self.src.find("<", self.pos)
                if next_lt == -1:
                    chunk = self.src[self.pos :]
                    self.pos = self.length
                else:
                    chunk = self.src[self.pos : next_lt]
                    self.pos = next_lt
                if chunk:
                    tokens.append(Token(kind="text", data=html_mod.unescape(chunk)))
        return tokens

    def _read_comment(self) -> Token:
        self.pos += 4
        end = self.src.find("-->", self.pos)
        if end == -1:
            data = self.src[self.pos :]
            self.pos = self.length
        else:
            data = self.src[self.pos : end]
            self.pos = end + 3
        return Token(kind="comment", data=data)

    def _read_doctype(self) -> Token:
        end = self.src.find(">", self.pos)
        if end == -1:
            data = self.src[self.pos :]
            self.pos = self.length
        else:
            data = self.src[self.pos : end + 1]
            self.pos = end + 1
        return Token(kind="doctype", data=data)

    def _read_end_tag(self) -> Token | None:
        self.pos += 2  # skip </
        self._skip_ws()
        name = self._read_name()
        end = self.src.find(">", self.pos)
        self.pos = self.length if end == -1 else end + 1
        if not name:
            return None
        return Token(kind="end", tag=name.lower())

    def _read_start_tag(self) -> Token | None:
        self.pos += 1  # skip <
        if self.pos < self.length and self.src[self.pos] == "!":
            end = self.src.find(">", self.pos)
            self.pos = self.length if end == -1 else end + 1
            return None
        name = self._read_name()
        if not name:
            return Token(kind="text", data="<")
        attrs: dict[str, str] = {}
        self_closing = False
        while self.pos < self.length:
            self._skip_ws()
            if self.pos >= self.length:
                break
            ch = self.src[self.pos]
            if ch == ">":
                self.pos += 1
                break
            if ch == "/" and self._peek(2) == "/>":
                self_closing = True
                self.pos += 2
                break
            attr_name = self._read_attr_name()
            if not attr_name:
                self.pos += 1
                continue
            attr_name = attr_name.lower()
            self._skip_ws()
            attr_val = ""
            if self.pos < self.length and self.src[self.pos] == "=":
                self.pos += 1
                self._skip_ws()
                attr_val = self._read_attr_value()
            attrs[attr_name] = html_mod.unescape(attr_val)
        return Token(kind="start", tag=name.lower(), attrs=attrs, self_closing=self_closing)

    def _read_raw_text(self, tag: str) -> str:
        pattern = re.compile(rf"</\s*{re.escape(tag)}\s*>", re.IGNORECASE)
        match = pattern.search(self.src, self.pos)
        if not match:
            data = self.src[self.pos :]
            self.pos = self.length
            return data
        data = self.src[self.pos : match.start()]
        self.pos = match.start()
        return html_mod.unescape(data) if tag == "title" else data

    def _skip_ws(self) -> None:
        while self.pos < self.length and self.src[self.pos].isspace():
            self.pos += 1

    def _read_name(self) -> str:
        start = self.pos
        while self.pos < self.length and (self.src[self.pos].isalnum() or self.src[self.pos] in "-_:"):
            self.pos += 1
        return self.src[start : self.pos]

    def _read_attr_name(self) -> str:
        start = self.pos
        while self.pos < self.length and self.src[self.pos] not in " \t\r\n=/>\"'":
            self.pos += 1
        return self.src[start : self.pos]

    def _read_attr_value(self) -> str:
        if self.pos >= self.length:
            return ""
        quote = self.src[self.pos]
        if quote in ('"', "'"):
            self.pos += 1
            end = self.src.find(quote, self.pos)
            if end == -1:
                val = self.src[self.pos :]
                self.pos = self.length
                return val
            val = self.src[self.pos : end]
            self.pos = end + 1
            return val
        start = self.pos
        while self.pos < self.length and self.src[self.pos] not in " \t\r\n>":
            self.pos += 1
        return self.src[start : self.pos]


@dataclass
class DOMNode:
    """A node in the parsed DOM tree."""

    node_type: str  # "document", "element", "text", "comment"
    tag: str = ""
    attrs: dict[str, str] = field(default_factory=dict)
    text: str = ""
    parent: "DOMNode | None" = field(default=None, repr=False)
    children: list["DOMNode"] = field(default_factory=list)
    node_id: int = 0

    @property
    def id(self) -> str:
        return self.attrs.get("id", "")

    @property
    def classes(self) -> list[str]:
        raw = self.attrs.get("class", "")
        return [c for c in raw.split() if c]

    def append_child(self, child: "DOMNode") -> None:
        child.parent = self
        self.children.append(child)

    def get_attribute(self, name: str, default: str = "") -> str:
        return self.attrs.get(name.lower(), default)

    def iter_nodes(self) -> Iterator["DOMNode"]:
        yield self
        for child in self.children:
            yield from child.iter_nodes()

    def iter_elements(self) -> Iterator["DOMNode"]:
        for node in self.iter_nodes():
            if node.node_type == "element":
                yield node

    def inner_text(self) -> str:
        if self.node_type == "text":
            return self.text
        if self.node_type == "comment":
            return ""
        if self.tag in {"script", "style", "head"}:
            return ""
        parts = [c.inner_text() for c in self.children]
        joined = "".join(parts)
        return re.sub(r"\s+", " ", joined).strip()

    def find_all(self, tag: str) -> list["DOMNode"]:
        t = tag.lower()
        return [n for n in self.iter_elements() if n.tag == t]

    def get_title(self) -> str:
        titles = self.find_all("title")
        if titles:
            return re.sub(r"\s+", " ", "".join(c.text for c in titles[0].children if c.node_type == "text")).strip()
        h1s = self.find_all("h1")
        if h1s:
            return h1s[0].inner_text()
        return ""

    def extract_styles(self) -> list[str]:
        out: list[str] = []
        for style_node in self.find_all("style"):
            raw = "".join(c.text for c in style_node.children if c.node_type == "text")
            if raw.strip():
                out.append(raw)
        return out

    def extract_linked_stylesheets(self) -> list[str]:
        hrefs: list[str] = []
        for link in self.find_all("link"):
            rel = link.get_attribute("rel").lower()
            href = link.get_attribute("href").strip()
            if "stylesheet" in rel and href:
                hrefs.append(href)
        return hrefs

    def extract_links(self) -> list[dict[str, str]]:
        links: list[dict[str, str]] = []
        for a in self.find_all("a"):
            href = a.get_attribute("href").strip()
            if href:
                links.append({"href": href, "text": a.inner_text() or href})
        return links

    def query_selector_all(self, selector: str) -> list["DOMNode"]:
        from .css_engine import matches_selector_list

        return [el for el in self.iter_elements() if matches_selector_list(el, selector)]

    def query_selector(self, selector: str) -> "DOMNode | None":
        res = self.query_selector_all(selector)
        return res[0] if res else None

    def element_count(self) -> int:
        return sum(1 for _ in self.iter_elements())

    def to_dict(self, max_depth: int = 24, _depth: int = 0) -> dict[str, Any]:
        if _depth > max_depth:
            return {"node_id": self.node_id, "type": self.node_type, "tag": self.tag, "truncated": True}
        data: dict[str, Any] = {
            "node_id": self.node_id,
            "type": self.node_type,
        }
        if self.node_type == "element":
            data["tag"] = self.tag
            data["attrs"] = dict(self.attrs)
            data["children"] = [c.to_dict(max_depth, _depth + 1) for c in self.children]
        elif self.node_type in {"text", "comment"}:
            data["text"] = self.text
        else:
            data["children"] = [c.to_dict(max_depth, _depth + 1) for c in self.children]
        return data


class HTMLParser:
    """Tree-building HTML parser producing a DOMNode document with diagnostics."""

    def __init__(self, source: str) -> None:
        self.source = source or ""
        self.warnings: list[str] = []
        self._next_id = 1

    def _alloc_id(self) -> int:
        nid = self._next_id
        self._next_id += 1
        return nid

    def parse(self) -> DOMNode:
        tokens = HTMLTokenizer(self.source).tokenize()
        doc = DOMNode(node_type="document", node_id=0)
        stack: list[DOMNode] = [doc]

        for tok in tokens:
            if tok.kind == "doctype":
                continue
            if tok.kind == "comment":
                stack[-1].append_child(DOMNode(node_type="comment", text=tok.data, node_id=self._alloc_id()))
            elif tok.kind == "text":
                if not tok.data:
                    continue
                # Collapse pure-whitespace directly inside document
                if stack[-1].node_type == "document" and not tok.data.strip():
                    continue
                stack[-1].append_child(DOMNode(node_type="text", text=tok.data, node_id=self._alloc_id()))
            elif tok.kind == "start":
                # Auto-close implied parent tags
                while len(stack) > 1:
                    top_tag = stack[-1].tag
                    if top_tag in AUTO_CLOSE_TAGS and tok.tag in AUTO_CLOSE_TAGS[top_tag]:
                        stack.pop()
                    else:
                        break
                el = DOMNode(
                    node_type="element",
                    tag=tok.tag,
                    attrs=dict(tok.attrs),
                    node_id=self._alloc_id(),
                )
                stack[-1].append_child(el)
                if not tok.self_closing and tok.tag not in VOID_ELEMENTS:
                    stack.append(el)
            elif tok.kind == "end":
                matched_idx = None
                for i in range(len(stack) - 1, 0, -1):
                    if stack[i].tag == tok.tag:
                        matched_idx = i
                        break
                if matched_idx is None:
                    self.warnings.append(f"Unmatched closing tag </{tok.tag}>")
                    continue
                while len(stack) > matched_idx:
                    closed = stack.pop()
                    if closed.tag != tok.tag:
                        self.warnings.append(f"Auto-closed <{closed.tag}> before </{tok.tag}>")

        while len(stack) > 1:
            unclosed = stack.pop()
            if unclosed.tag not in {"html", "head", "body"}:
                self.warnings.append(f"Unclosed tag <{unclosed.tag}> at end of document")

        return doc


def parse_html(source: str) -> tuple[DOMNode, list[str]]:
    """Convenience helper returning (DOMNode document, parser warnings)."""
    parser = HTMLParser(source)
    doc = parser.parse()
    return doc, parser.warnings
