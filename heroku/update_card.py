"""Build the interactive update preview from fetched Git revisions."""

from herokutl.tl import types as tl

from . import version


def _heading(emoji, alt, title):
    return tl.TextConcat([tl.TextCustomEmoji(emoji, alt), tl.TextPlain("  " + title)])


def article(data, ru, photo=None):
    current, upcoming = data["current"], data["upcoming"]
    same = current == upcoming
    blocks = []
    if photo:
        blocks.append(tl.PageBlockPhoto(
            photo.id, tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())
        ))
    title = ("Сборки" if ru else "Builds") if not same else (
        "Установлена последняя сборка" if ru else "Already up to date"
    )
    rows = []
    for label, sha in [
        ("Текущая" if ru else "Current", current),
        ("Последняя" if ru else "Latest", upcoming),
    ]:
        link = tl.TextUrl(tl.TextPlain("#" + sha[:8]), f"{version.REPO_URL}/commit/{sha}", 0)
        rows.append(tl.PageTableRow([
            tl.PageTableCell(text=tl.TextBold(tl.TextPlain(label))),
            tl.PageTableCell(text=link, align_right=True),
        ]))
    blocks.append(tl.PageBlockTable(
        _heading(5296736570609546643, "✨", title), rows, striped=True, compact=True
    ))
    if not same:
        count = data["count"]
        changes = "Изменения" if ru else "Changes"
        blocks.append(tl.PageBlockSubheader(
            _heading(5873153278023307367, "🗂️", f"{changes}  ·  {count}")
        ))
        items = [
            tl.PageListItemText(tl.TextUrl(
                tl.TextPlain(subject), f"{version.REPO_URL}/commit/{sha}", 0
            )) for sha, subject in data["changes"]
        ]
        if items:
            blocks.append(tl.PageBlockList(items))
        else:
            blocks.append(tl.PageBlockParagraph(tl.TextPlain(
                "Нет новых коммитов в целевой ветке" if ru else "No incoming commits"
            )))
        blocks.append(tl.PageBlockParagraph(tl.TextUrl(
            tl.TextPlain("Сравнить сборки ↗" if ru else "Compare builds ↗"),
            f"{version.REPO_URL}/compare/{current}...{upcoming}", 0
        )))
    return tl.InputRichMessage(blocks, photos=[photo] if photo else None)
