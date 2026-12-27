"""Telegram article and caption for the built-in info command."""

import contextlib
from html import escape

from herokutl.tl import types as tl
from herokutl.tl.functions.messages import UploadMediaRequest
from herokutl.utils import get_input_document, get_input_photo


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
        heading = _heading(emoji, alt, title)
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
    """Rich 8info article: the local system banner carries every detail."""
    blocks = []
    if photo is not None:
        blocks.append(tl.PageBlockPhoto(
            photo.id, tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())
        ))
    blocks.append(tl.PageBlockHeading1(tl.TextConcat([
        tl.TextCustomEmoji(5296736570609546643, "🌟"),
        tl.TextPlain(" lafix — " + ("данные о системе" if ru else "system info")),
    ])))
    return tl.InputRichMessage(blocks, photos=[photo] if photo is not None else None)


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


async def send_with_banner(message, image, build, buttons=None):
    """Edit a fresh message into a native rich article with a locally uploaded banner.

    Telegram rejects an InputPhoto in an inline-bot rich message when the photo
    was uploaded by a different account, so both upload and edit must use the
    userbot client.
    """
    from .utils.messages import answer

    target = await answer(message, "…")
    try:
        client = target.client
        photo = await upload(client, target.peer_id, image)
        await client.edit_rich_message(
            target.peer_id,
            target,
            rich_message=build(photo),
            buttons=buttons,
        )
    except Exception:
        if getattr(target, "id", None) != getattr(message, "id", None):
            with contextlib.suppress(Exception):
                await target.delete()
        raise
    return target


def _heading(icon, alt, label):
    return tl.TextConcat([tl.TextCustomEmoji(icon, alt), tl.TextPlain("  " + label)])


async def ping_article(message, banner, animated, ms, uptime, ru):
    """Put an uploaded banner and native Telegram statistics in one article."""
    client, peer = message.client, message.peer_id
    if isinstance(banner, str):
        media_type = tl.InputMediaDocumentExternal if animated else tl.InputMediaPhotoExternal
        media = await client(UploadMediaRequest(peer, media_type(banner)))
    else:
        media = banner
    caption = tl.PageCaption(tl.TextEmpty(), tl.TextEmpty())
    if animated:
        document = media.id if isinstance(media, tl.InputMediaDocument) else get_input_document(media.document)
        block = tl.PageBlockVideo(document.id, caption, autoplay=True, loop=True)
        files = {"documents": [document]}
    else:
        photo = get_input_photo(media.photo)
        block = tl.PageBlockPhoto(photo.id, caption)
        files = {"photos": [photo]}
    metrics = [
        (5920515922505765329, "⚡", "Пинг" if ru else "Ping",
         f"{ms:g} " + ("мс" if ru else "ms")),
        (5900104897885376843, "🕓", "Время работы" if ru else "Uptime", uptime),
    ]
    rows = [
        tl.PageTableRow([
            tl.PageTableCell(text=_heading(icon, alt, label)),
            tl.PageTableCell(text=tl.TextBold(tl.TextPlain(value)), align_right=True),
        ]) for icon, alt, label, value in metrics
    ]
    table = tl.PageBlockTable(
        _heading(5296736570609546643, "✨", "lafix  ·  Telegram"),
        rows, compact=True, striped=True,
    )
    await client.edit_rich_message(
        peer, message, rich_message=tl.InputRichMessage([block, table], **files)
    )
