import html
import re
from html.parser import HTMLParser

_BLOCKS = frozenset({
    "p", "div", "section", "article", "header", "footer", "aside",
    "h1", "h2", "h3", "h4", "h5", "h6", "details", "summary",
    "blockquote", "pre", "ul", "ol", "li", "table", "tr",
    "figure", "figcaption", "tg-math-block",
})
_BLOCKS_OR_BREAK = _BLOCKS | frozenset({"br", "hr"})
_SPECIAL_HTML_RE = re.compile(r"<(?:!|\?|script\b|style\b)", re.IGNORECASE)
_FAST_TAG_RE = re.compile(
    r"<(/?)([a-zA-Z][a-zA-Z0-9:-]*)(?:\s+([^\s<>\"'][^<>\"']*(?:\"[^\"]*\"|'[^']*'[^<>\"']*)*))?(/?)\s*>"
)
_ATTR_RE = re.compile(
    r"\s*([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'<>`]+)))?"
)


class _RichGrepParser(HTMLParser):
    _blocks = {
        "p", "div", "section", "article", "header", "footer", "aside",
        "h1", "h2", "h3", "h4", "h5", "h6", "details", "summary",
        "blockquote", "pre", "ul", "ol", "li", "table", "tr",
        "figure", "figcaption", "tg-math-block",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = [[]]
        self.emoji_id = None
        self.hidden = 0

    def _break(self):
        if self.lines[-1]:
            self.lines.append([])

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if self.hidden:
            return
        attrs = dict(attrs)
        if tag in self._blocks or tag in {"br", "hr"}:
            self._break()
        elif tag in {"td", "th"} and self.lines[-1]:
            self.lines[-1].append(("\t", None))
        elif tag in {"emoji", "tg-emoji"}:
            self.emoji_id = attrs.get("emoji-id") or attrs.get("id")
        elif tag == "img":
            src = attrs.get("src", "")
            if src.startswith("tg://emoji?id="):
                emoji_id = src.removeprefix("tg://emoji?id=").split("&", 1)[0]
                self.lines[-1].append((attrs.get("alt", ""), emoji_id))

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
            return
        if self.hidden:
            return
        if tag in self._blocks:
            self._break()
        elif tag in {"emoji", "tg-emoji"}:
            self.emoji_id = None

    def handle_data(self, data):
        if self.hidden:
            return
        for index, part in enumerate(data.splitlines(keepends=True)):
            text = part.rstrip("\r\n")
            if text:
                self.lines[-1].append((text, self.emoji_id))
            if part.endswith(("\r", "\n")):
                self._break()


def _parse_attrs_fast(raw: str | None) -> dict[str, str | None] | None:
    if not raw:
        return {}
    out: dict[str, str | None] = {}
    pos = 0
    n = len(raw)
    match = _ATTR_RE.match
    while pos < n:
        if raw[pos].isspace():
            pos += 1
            continue
        m = match(raw, pos)
        if m is None:
            return None
        val = m.group(2)
        if val is None:
            val = m.group(3)
        if val is None:
            val = m.group(4)
            if val is not None and val.startswith("="):
                return None
        if val is not None and "&" in val:
            val = html.unescape(val)
        out[m.group(1).lower()] = val
        pos = m.end()
    return out


def _fast_parse_lines(source: str) -> list[list[tuple[str, str | None]]] | None:
    if _SPECIAL_HTML_RE.search(source):
        return None
    lines: list[list[tuple[str, str | None]]] = [[]]
    cur = lines[0]
    emoji_id = None
    last = 0
    unescape = html.unescape
    blocks = _BLOCKS
    blocks_or_break = _BLOCKS_OR_BREAK

    for m in _FAST_TAG_RE.finditer(source):
        start = m.start()
        if start > last:
            data = source[last:start]
            if "<" in data:
                return None
            if "&" in data:
                data = unescape(data)
            if "\n" not in data and "\r" not in data:
                cur.append((data, emoji_id))
            else:
                for part in data.splitlines(keepends=True):
                    text = part.rstrip("\r\n")
                    if text:
                        cur.append((text, emoji_id))
                    if part.endswith(("\r", "\n")) and cur:
                        cur = []
                        lines.append(cur)

        raw_attrs = m.group(3)
        closing = bool(m.group(1))
        tag = m.group(2).lower()
        is_self_closing = bool(m.group(4)) or (
            raw_attrs is not None and raw_attrs.rstrip().endswith("/")
        )
        if is_self_closing:
            if not closing and tag in ("br", "hr") and not (raw_attrs and raw_attrs.strip() != "/"):
                if cur:
                    cur = []
                    lines.append(cur)
                last = m.end()
                continue
            return None
        if closing:
            if tag in blocks:
                if cur:
                    cur = []
                    lines.append(cur)
            elif tag in ("emoji", "tg-emoji"):
                emoji_id = None
        else:
            if tag in blocks_or_break:
                if cur:
                    cur = []
                    lines.append(cur)
            elif tag in ("td", "th"):
                if cur:
                    cur.append(("\t", None))
            elif tag in ("emoji", "tg-emoji"):
                attrs = _parse_attrs_fast(raw_attrs)
                if attrs is None:
                    return None
                emoji_id = attrs.get("emoji-id") or attrs.get("id")
            elif tag == "img":
                attrs = _parse_attrs_fast(raw_attrs)
                if attrs is None:
                    return None
                src = attrs.get("src") or ""
                if src.startswith("tg://emoji?id="):
                    eid = src.removeprefix("tg://emoji?id=").split("&", 1)[0]
                    cur.append((attrs.get("alt") or "", eid))
        last = m.end()

    if last < len(source):
        data = source[last:]
        if "<" in data:
            return None
        if "&" in data:
            data = unescape(data)
        if "\n" not in data and "\r" not in data:
            cur.append((data, emoji_id))
        else:
            for part in data.splitlines(keepends=True):
                text = part.rstrip("\r\n")
                if text:
                    cur.append((text, emoji_id))
                if part.endswith(("\r", "\n")) and cur:
                    cur = []
                    lines.append(cur)

    return lines


def filter_rich_lines(source: str, include: str, exclude: str) -> list[str]:
    lines = _fast_parse_lines(source) if "<" in source else None
    if lines is None:
        if "<" not in source and "&" not in source:
            normalized = (
                source.replace("\r\n", "\n").replace("\r", "\n")
                if "\r" in source
                else source
            )
            lines = [[(line, None)] for line in normalized.split("\n") if line]
        else:
            parser = _RichGrepParser()
            parser.feed(source)
            parser.close()
            lines = parser.lines

    escape = html.escape
    inc_len = len(include)
    result = []
    for chunks in lines:
        if not chunks:
            continue
        visible = chunks[0][0] if len(chunks) == 1 else "".join(t for t, _ in chunks)
        if not visible.strip():
            continue
        if include and include not in visible:
            continue
        if exclude and exclude in visible:
            continue

        if not include:
            rendered = []
            for text, emoji_id in chunks:
                body = escape(text, quote=False) if ("&" in text or "<" in text or ">" in text) else text
                if emoji_id and emoji_id.isdecimal():
                    body = f'<tg-emoji emoji-id="{emoji_id}">{body}</tg-emoji>'
                rendered.append(body)
            result.append("".join(rendered))
            continue

        matches = []
        pos = 0
        while (pos := visible.find(include, pos)) >= 0:
            matches.append((pos, pos + inc_len))
            pos += inc_len

        rendered = []
        offset = 0
        m_idx = 0
        m_len = len(matches)
        for text, emoji_id in chunks:
            t_len = len(text)
            chunk_end = offset + t_len
            while m_idx < m_len and matches[m_idx][1] <= offset:
                m_idx += 1
            if m_idx >= m_len or matches[m_idx][0] >= chunk_end:
                body = escape(text, quote=False) if ("&" in text or "<" in text or ">" in text) else text
            else:
                pieces = []
                cursor = 0
                j = m_idx
                while j < m_len and matches[j][0] < chunk_end:
                    start, end = matches[j]
                    left = start - offset if start > offset else 0
                    right = end - offset if end < chunk_end else t_len
                    if left < right:
                        pieces.append(escape(text[cursor:left], quote=False))
                        pieces.append("<u>" + escape(text[left:right], quote=False) + "</u>")
                        cursor = right
                    j += 1
                pieces.append(escape(text[cursor:], quote=False))
                body = "".join(pieces)
            if emoji_id and emoji_id.isdecimal():
                body = f'<tg-emoji emoji-id="{emoji_id}">{body}</tg-emoji>'
            rendered.append(body)
            offset = chunk_end
        result.append("".join(rendered))
    return result
