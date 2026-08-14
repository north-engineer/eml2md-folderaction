"""A small, dependency-free HTML -> Markdown converter aimed at email.

It is deliberately narrow. Email HTML is mostly Outlook and Gmail output:
paragraphs, <br>, nested lists, links, inline images referenced by ``cid:``,
tables used for layout, and a wall of inline styles. The goal is readable
markdown that keeps the information a reader (or an agent grepping the vault)
needs, not a faithful rendering.
"""

import re
from html import unescape
from html.parser import HTMLParser
from typing import Callable, Dict, List, Optional

SKIP_CONTENT = {"script", "style", "head", "title", "meta", "link", "base"}
BLOCK = {
    "p", "div", "section", "article", "header", "footer", "aside", "main",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote",
    "pre", "table", "tr", "hr", "br", "dl", "dt", "dd", "form", "fieldset",
}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


class _Converter(HTMLParser):
    def __init__(self, resolve_cid: Optional[Callable[[str], Optional[str]]] = None):
        super().__init__(convert_charrefs=True)
        self.resolve_cid = resolve_cid or (lambda cid: None)
        self.out: List[str] = []
        self.skip_depth = 0
        self.pre_depth = 0
        self.quote_depth = 0
        self.list_stack: List[Dict] = []   # {"type": "ul"|"ol", "n": int}
        self.pending_marker: Optional[str] = None
        self.link: Optional[str] = None
        self.link_start: Optional[int] = None
        self.in_table = False
        self.table_rows: List[List[str]] = []
        self.row: Optional[List[str]] = None
        self.cell: Optional[List[str]] = None
        self.emitted_cids: List[str] = []
        self.emphasis: List[List] = []     # [marker, index] per open span

    # -- output plumbing ----------------------------------------------------
    def _write(self, text: str):
        if self.cell is not None:
            self.cell.append(text)
        else:
            self.out.append(text)

    def _tail(self) -> str:
        return "".join(self.out[-4:]) if self.out else ""

    def _newline(self, count: int = 1):
        if self.cell is not None:
            self.cell.append(" ")
            return
        if not self.out:
            return
        text = "".join(self.out)
        existing = len(text) - len(text.rstrip("\n"))
        if existing >= count:
            return
        self.out.append("\n" * (count - existing))

    def _prefix(self) -> str:
        parts = []
        if self.quote_depth:
            parts.append("> " * self.quote_depth)
        if self.list_stack:
            parts.append("    " * (len(self.list_stack) - 1))
        return "".join(parts)

    def _start_block(self, blank_line: bool = True):
        self._newline(2 if blank_line else 1)
        prefix = self._prefix()
        if prefix:
            self._write(prefix)

    # -- HTMLParser hooks ---------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs = {k.lower(): (v or "") for k, v in attrs}
        if self.skip_depth or tag in SKIP_CONTENT:
            if tag in SKIP_CONTENT:
                self.skip_depth += 1
            return

        if tag == "br":
            if self.cell is not None:
                self.cell.append(" ")
            else:
                self._write("  ")
                self._newline(1)
                self._write(self._prefix())
            return
        if tag == "hr":
            self._start_block()
            self._write("---")
            self._newline(2)
            return
        if tag == "img":
            self._image(attrs)
            return
        if tag in HEADINGS:
            self._start_block()
            self._write("#" * HEADINGS[tag] + " ")
            return
        if tag in ("ul", "ol"):
            if self.list_stack:
                self._newline(1)
            else:
                self._newline(2)
            self.list_stack.append({"type": tag, "n": 0})
            return
        if tag == "li":
            if not self.list_stack:
                self.list_stack.append({"type": "ul", "n": 0})
            lst = self.list_stack[-1]
            lst["n"] += 1
            marker = "- " if lst["type"] == "ul" else "%d. " % lst["n"]
            self._newline(1)
            self._write(self._prefix() + marker)
            return
        if tag == "blockquote":
            self._newline(2)
            self.quote_depth += 1
            return
        if tag == "pre":
            self._start_block()
            self._write("```")
            self._newline(1)
            self.pre_depth += 1
            return
        if tag == "code" and not self.pre_depth:
            self._write("`")
            return
        if tag in ("strong", "b"):
            self._open_emphasis("**")
            return
        if tag in ("em", "i"):
            self._open_emphasis("*")
            return
        if tag == "a":
            href = attrs.get("href", "").strip()
            self.link = href
            self.link_start = len(self.out)
            return
        if tag == "table":
            self.in_table = True
            self.table_rows = []
            return
        if tag == "tr" and self.in_table:
            self.row = []
            return
        if tag in ("td", "th") and self.in_table:
            self.cell = []
            return
        if tag in BLOCK:
            self._start_block()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in SKIP_CONTENT:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return

        if tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            if not self.list_stack:
                self._newline(2)
            return
        if tag == "li":
            self._newline(1)
            return
        if tag == "blockquote":
            self.quote_depth = max(0, self.quote_depth - 1)
            self._newline(2)
            return
        if tag == "pre":
            self.pre_depth = max(0, self.pre_depth - 1)
            self._newline(1)
            self._write("```")
            self._newline(2)
            return
        if tag == "code" and not self.pre_depth:
            self._write("`")
            return
        if tag in ("strong", "b"):
            self._close_emphasis("**")
            return
        if tag in ("em", "i"):
            self._close_emphasis("*")
            return
        if tag == "a":
            self._close_link()
            return
        if tag in ("td", "th") and self.in_table:
            if self.row is not None:
                self.row.append(_squeeze("".join(self.cell or [])))
            self.cell = None
            return
        if tag == "tr" and self.in_table:
            if self.row:
                self.table_rows.append(self.row)
            self.row = None
            return
        if tag == "table":
            self.in_table = False
            self._flush_table()
            return
        if tag in HEADINGS or tag in BLOCK:
            self._newline(2)

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.pre_depth:
            self._write(data)
            return
        text = _squeeze(data)
        if not text:
            return
        if self.cell is None and self.quote_depth and \
                "".join(self.out[-2:]).endswith("\n"):
            self.out.append(self._prefix())     # bare text inside a blockquote
        tail = self._tail() if self.cell is None else "".join(self.cell[-2:])
        if text.startswith(" ") and (not tail or tail.endswith((" ", "\n", ">"))):
            text = text.lstrip(" ")
        if not text:
            return
        self._write(text)

    # -- helpers ------------------------------------------------------------
    def _open_emphasis(self, marker: str):
        """Emphasis is written optimistically and withdrawn if it wrapped
        nothing -- email HTML is full of empty <b></b> and <span> shells."""
        if self.cell is not None:
            self.cell.append(marker)
            return
        self.emphasis.append([marker, len(self.out)])
        self.out.append(marker)

    def _close_emphasis(self, marker: str):
        if self.cell is not None:
            self.cell.append(marker)
            return
        while self.emphasis and self.emphasis[-1][0] != marker:
            self.emphasis.pop()
        if not self.emphasis:
            return
        _, index = self.emphasis.pop()
        inner = "".join(self.out[index + 1:])
        if not inner.strip():
            del self.out[index:]
            self.out.append(inner)
            return
        # Markdown will not emphasise across the padding, so keep it outside.
        lead = inner[: len(inner) - len(inner.lstrip())]
        trail = inner[len(inner.rstrip()):]
        core = inner.strip()
        if lead and "".join(self.out[:index])[-1:] in (" ", "\n", ""):
            lead = ""
        del self.out[index:]
        self.out.append("%s%s%s%s%s" % (lead, marker, core, marker, trail))

    def _image(self, attrs):
        src = attrs.get("src", "").strip()
        alt = _squeeze(attrs.get("alt", "")).strip()
        if src.lower().startswith("cid:"):
            cid = src[4:].strip().strip("<>")
            name = self.resolve_cid(cid)
            if name:
                self.emitted_cids.append(cid)
                self._newline(1)
                self._write("![[%s]]" % name)
                self._newline(1)
                self._write(self._prefix())
                return
            self._write("[inline image%s]" % (": " + alt if alt else ""))
            return
        if src.startswith("data:"):
            self._write("[embedded image%s]" % (": " + alt if alt else ""))
            return
        if src:
            self._write("![%s](%s)" % (alt, src))
        elif alt:
            self._write("[%s]" % alt)

    def _close_link(self):
        href, self.link = self.link, None
        start, self.link_start = self.link_start, None
        if href is None or self.cell is not None:
            return
        text = "".join(self.out[start:]) if start is not None else ""
        label = text.strip()
        if not href or href.startswith(("#", "javascript:")):
            return
        if not label:
            del self.out[start:]
            self.out.append("<%s>" % href)
            return
        bare = href[7:] if href.lower().startswith("mailto:") else href
        if label == bare or label == bare.rstrip("/"):
            return                      # link text already is the URL
        leading = text[: len(text) - len(text.lstrip())]
        trailing = text[len(text.rstrip()):]
        del self.out[start:]
        self.out.append("%s[%s](%s)%s" % (leading, label, _escape_url(href), trailing))

    def _flush_table(self):
        rows = [r for r in self.table_rows if any(c.strip() for c in r)]
        self.table_rows = []
        if not rows:
            return
        width = max(len(r) for r in rows)
        # Single-column tables are layout scaffolding, not data: unwrap them.
        if width == 1:
            for row in rows:
                text = row[0].strip()
                if text:
                    self._start_block()
                    self._write(text)
            self._newline(2)
            return
        rows = [r + [""] * (width - len(r)) for r in rows]
        self._newline(2)
        lines = ["| " + " | ".join(c.replace("|", "\\|").strip() or " " for c in rows[0]) + " |",
                 "|" + "|".join([" --- "] * width) + "|"]
        for row in rows[1:]:
            lines.append("| " + " | ".join(c.replace("|", "\\|").strip() or " " for c in row) + " |")
        self._write("\n".join(lines))
        self._newline(2)

    def result(self) -> str:
        return _tidy("".join(self.out))


_WS = re.compile("[ \\t\\r\\f\\v\u00a0\u200b\u200c\ufeff]+")
_BLANKS = re.compile(r"\n{3,}")
_TRAIL = re.compile(r"[ \t]+\n")
_EMPTY_QUOTE = re.compile(r"^>[ >]*$", re.M)


def _squeeze(text: str) -> str:
    return _WS.sub(" ", text.replace("\n", " "))


def _escape_url(url: str) -> str:
    url = url.strip()
    if any(ch in url for ch in " ()<>"):
        return "<%s>" % url
    return url


def _tidy(text: str) -> str:
    text = _TRAIL.sub("\n", text)
    text = _EMPTY_QUOTE.sub(">", text)
    text = _BLANKS.sub("\n\n", text)
    return text.strip("\n")


def html_to_markdown(html: str,
                     resolve_cid: Optional[Callable[[str], Optional[str]]] = None):
    """Convert an HTML email body to markdown.

    ``resolve_cid`` maps a Content-ID to an exported attachment filename; when
    it returns a name the image is embedded inline as an Obsidian wikilink.

    Returns ``(markdown, cids_used)``.
    """
    conv = _Converter(resolve_cid)
    conv.feed(unescape_safely(html))
    conv.close()
    return conv.result(), conv.emitted_cids


def unescape_safely(html: str) -> str:
    """Undo the handful of entity forms HTMLParser leaves in attributes."""
    # HTMLParser handles character references in text nodes; conditional
    # comments (Outlook) are stripped so their markup does not leak through.
    html = re.sub(r"<!--\[if[^\]]*\]>.*?<!\[endif\]-->", "", html, flags=re.S | re.I)
    return html


def strip_tags(html: str) -> str:
    """Last-resort plain text from HTML (used only when conversion fails)."""
    html = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br[^>]*>", "\n", html)
    html = re.sub(r"(?i)</(p|div|tr|li|h[1-6])>", "\n", html)
    return _tidy(unescape(re.sub(r"(?s)<[^>]+>", "", html)))
