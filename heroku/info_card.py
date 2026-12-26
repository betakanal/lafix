"""Telegram article and caption for the built-in info command."""

from html import escape

from herokutl.tl import types as tl
from herokutl.tl.functions.messages import UploadMediaRequest
from herokutl.utils import get_input_photo


def sections(data, ru, include_metrics=False):
    groups = [
        (5296736570609546643, "✨", "Профиль" if ru else "Profile", [
            ("Владелец" if ru else "Owner", data["owner"], data["profile"]),
            ("Префикс" if ru else "Prefix", data["prefix"], None),
            ("Сборка" if ru else "Build", data["build"], data["commit"]),
            ("Обновление" if ru else "Update", data["status"], None),
        ]),
        (5341715473882955310, "⚙️", "Система" if ru else "System", [
            ("ОС" if ru else "OS", data["os"], None),
            ("Ядро" if ru else "Kernel", data["kernel"], None),
            ("Python", data["python"], None),
            ("HerokuTL", data["tl"], None),
        ]),
    ]
    if include_metrics:
        groups.insert(0, (5920515922505765329, "⚡️", "lafix " + data["version"], [
            ("Отклик" if ru else "Latency", data["ping"], None),
            ("Время работы" if ru else "Uptime", data["elapsed"], None),
            ("Модули" if ru else "Modules", str(data["modules"]), None),
        ]))
    return groups


def article(data, ru, photo):
    blocks = []
    if photo:
        blocks.append(tl.PageBlockPhoto(
            photo.id, tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())
        ))
    for emoji, alt, title, rows in sections(data, ru, not photo):
        heading = tl.TextConcat([tl.TextCustomEmoji(emoji, alt), tl.TextPlain("  " + title)])
        table = []
        for label, value, url in rows:
            text = tl.TextPlain(value)
            table.append(tl.PageTableRow([
                tl.PageTableCell(text=tl.TextBold(tl.TextPlain(label))),
                tl.PageTableCell(text=tl.TextUrl(text, url, 0) if url else text,
                                 align_right=True),
            ]))
        blocks.append(tl.PageBlockTable(heading, table, striped=True, compact=True))
    return tl.InputRichMessage(blocks, photos=[photo] if photo else None)


def system_article(data, ru, photo):
    """Rich 8info article where the system banner replaces the System details."""
    blocks = [
        tl.PageBlockPhoto(photo.id, tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())),
        tl.PageBlockHeading1(tl.TextConcat([
            tl.TextCustomEmoji(5296736570609546643, "✨"),
            tl.TextPlain(" lafix"),
        ])),
        tl.PageBlockParagraph(tl.TextPlain(
            f"{data['me']} · {data['version']} · {data['prefix']}"
        )),
        tl.PageBlockBlockquote(tl.TextConcat([
            tl.TextBold(tl.TextPlain("Ping")),
            tl.TextPlain(f"  {data['ping']} ms\n"),
            tl.TextBold(tl.TextPlain("Время работы" if ru else "Uptime")),
            tl.TextPlain(f"  {data['uptime']}"),
        ]), tl.TextEmpty()),
    ]
    return tl.InputRichMessage(blocks, photos=[photo])


def caption(data, ru, include_metrics=False):
    parts = []
    for emoji, alt, title, rows in sections(data, ru, include_metrics):
        lines = []
        for label, value, url in rows:
            value = escape(value)
            link = f'<a href="{escape(url)}">{value}</a>' if url else f"<code>{value}</code>"
            lines.append(f"{label}  ·  {link}")
        body = "\n".join(lines)
        parts.append(f'<tg-emoji emoji-id="{emoji}">{alt}</tg-emoji> <b>{title}</b>\n'
                     f"<blockquote>{body}</blockquote>")
    return "\n\n".join(parts)


async def upload(client, peer, image):
    file = await client.upload_file(image)
    media = await client(UploadMediaRequest(peer, tl.InputMediaUploadedPhoto(file)))
    return get_input_photo(media.photo)
