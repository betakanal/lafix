"""Native Telegram rich article for the 8help module directory."""

import re

from herokutl.tl import types as tl

EMOJI = 5870772616305839506
ALT = "👥"
HEADER_EMOJI = 5341492148468465410
HEADER_ALT = "📦"


def _plain(html_text):
    return re.sub(r"<[^>]+>", "", html_text or "").strip()


def _heading(header):
    text = _plain(header)
    for prefix in (HEADER_ALT, ALT):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
            break
    return tl.PageBlockParagraph(tl.TextConcat([
        tl.TextCustomEmoji(HEADER_EMOJI, HEADER_ALT),
        tl.TextBold(tl.TextPlain("  " + text)),
    ]))


def _line(name, items):
    parts = [
        tl.TextCustomEmoji(EMOJI, ALT),
        tl.TextPlain("  "),
        tl.TextBold(tl.TextPlain(name)),
    ]
    if items:
        parts.append(tl.TextPlain(": (" + " | ".join(items) + ")"))
    return tl.PageBlockParagraph(tl.TextConcat(parts))


def article(header, sections, ru, photo=None, notice=None, partial_load=None):
    """Build a rich article with a local banner and collapsible module sections."""
    blocks = []
    if photo:
        blocks.append(tl.PageBlockPhoto(
            photo.id, tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())
        ))
    blocks.append(_heading(header))
    if notice:
        blocks.append(tl.PageBlockParagraph(tl.TextItalic(tl.TextPlain(_plain(notice)))))
    for title, rows in sections:
        content = [
            _line(name, items)
            for name, items in sorted(rows, key=lambda row: row[0].casefold())
        ]
        if content:
            blocks.append(tl.PageBlockDetails(content, tl.TextPlain(title), open=False))
    if partial_load:
        blocks.append(tl.PageBlockParagraph(tl.TextPlain(_plain(partial_load))))
    return tl.InputRichMessage(blocks, photos=[photo] if photo else None)
