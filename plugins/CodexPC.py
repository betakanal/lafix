"""Send explicit questions to a paired PC bot. No keys on the phone."""
import asyncio
import base64
import secrets
import time
from collections import deque

from .. import loader, utils


class BridgeFailure(Exception):
    pass


async def exchange(client, bot, query):
    for attempt in range(3):
        try:
            results = await client.inline_query(bot, query)
            parts = [getattr(r.result.send_message, "message", "") for r in results]
            if parts and all(text.startswith("PC:") for text in parts):
                return "".join(text[3:] for text in parts)
            reason = "Пустой ответ Telegram" if not parts else "Неизвестный формат inline-ответа"
        except Exception as exc:
            reason = "Ошибка запроса Telegram · " + type(exc).__name__
        if attempt < 2:
            await asyncio.sleep(2 + attempt)
    raise BridgeFailure(reason)


async def ask_pc(client, bot, question, mode="pc"):
    token = secrets.token_hex(12)
    encoded = base64.b64encode(question.encode()).decode()
    parts = [encoded[i:i + 184] for i in range(0, len(encoded), 184)]
    index = 0
    deadline = asyncio.get_running_loop().time() + 780
    while asyncio.get_running_loop().time() < deadline:
        query = f"{mode}:{token}:{index}:{len(parts)}:{parts[index]}"
        body = await exchange(client, bot, query)
        if body.startswith("ok:") and len(body) > 3:
            return body[3:]
        if body == "next" and index + 1 < len(parts):
            index += 1
        elif body == "wait":
            await asyncio.sleep(4)
        elif body == "busy":
            return "ПК занят. Повтори запрос позже."
        else:
            raise BridgeFailure("Мост принял запрос, но Codex не вернул ответ.")
    raise BridgeFailure("Время ожидания ответа Codex истекло.")



@loader.tds
class CodexPCMod(loader.Module):
    """Мост к локальному Codex. Ответ публикуется в чате вызова."""

    strings = {"name": "CodexPC"}

    def __init__(self):
        self.guests = {}
        self.active = set()
        self.starts = deque()

    @loader.command()
    @loader.owner
    async def codexguests(self, message):
        """on / off — разрешить или запретить гостевые вопросы в этом чате."""
        if not message.out or message.sender_id != self.tg_id or message.via_bot_id:
            return
        chat = message.chat_id
        enabled = set(self.get("guest_chats", []))
        arg = (utils.get_args_raw(message) or "").strip().lower()
        if arg == "on":
            if not self.get("pc_bot"):
                return await utils.answer(message, "Сначала привяжи бота моста.")
            enabled.add(chat)
        elif arg == "off":
            enabled.discard(chat)
            self.guests = {k:v for k,v in self.guests.items() if k[0] != chat}
        self.set("guest_chats", sorted(enabled))
        state = "включён" if chat in enabled else "выключен"
        await utils.answer(message, f"Гостевой режим {state}. Вопросы идут в Codex на ПК. "
                           f"Команда — {self.get_prefix()}codex вопрос")

    @loader.watcher("only_messages")
    async def watcher(self, message):
        if (message.out or message.sender_id == self.tg_id or not message.sender_id
                or message.sender_id < 0 or message.via_bot_id or message.fwd_from
                or message.edit_date or message.chat_id not in self.get("guest_chats", [])):
            return
        pieces = (message.raw_text or "").split(maxsplit=1)
        if len(pieces) != 2 or pieces[0].lower() != (self.get_prefix() + "codex").lower():
            return
        question = pieces[1].strip()
        bot = self.get("pc_bot")
        if not bot or not question or len(question) > 1200:
            return
        sender = await message.get_sender()
        if not sender or getattr(sender, "bot", False):
            return
        header = message.reply_to
        topic = (header.reply_to_top_id or header.reply_to_msg_id) if getattr(
            header, "forum_topic", False) else None
        key = (message.chat_id, message.sender_id, topic)
        now = time.monotonic()
        while self.starts and now - self.starts[0] >= 60:
            self.starts.popleft()
        self.guests = {k:v for k,v in self.guests.items() if now - v[0] < 1800}
        last, mode = self.guests.get(key, (-100, "g" + secrets.token_hex(12)))
        if key in self.active or now - last < 30 or len(self.starts) >= 5 or len(self.active) >= 2:
            return
        self.guests[key] = (now, mode)
        self.starts.append(now)
        self.active.add(key)
        try:
            status = await message.reply("Codex · думаю…")
            try:
                text = await ask_pc(self.client, bot, question, mode)
            except Exception:
                text = "Гостевой режим недоступен. Проверь мост на ПК."
            if self.guests.get(key) != (now, mode):
                return await status.edit("Гостевой режим отключён.")
            await status.edit("Codex · " + text[:1900], parse_mode=None, link_preview=False)
            for i in range(1900, len(text), 1900):
                await message.reply("Codex · " + text[i:i+1900], parse_mode=None, link_preview=False)
        finally:
            self.active.discard(key)

    @loader.command()
    @loader.owner
    async def codexbind(self, message):
        """Отправь эту команду в личке с уже привязанным ботом на ПК."""
        if not message.out or message.sender_id != self.tg_id or not message.is_private:
            return
        bot = await message.get_chat()
        if not getattr(bot, "bot", False):
            return await utils.answer(message, "Открой личку с ботом моста.")
        self.set("pc_bot", bot.id)
        await utils.answer(message, "Бот выбран. Ответы появятся в том чате, где вызвана команда.")

    @loader.command()
    @loader.owner
    async def codexping(self, message):
        """Проверка связи с ПК без запроса модели."""
        if not message.out or message.sender_id != self.tg_id or message.via_bot_id:
            return
        bot = self.get("pc_bot")
        if not bot:
            return await utils.answer(message, "Сначала привяжи бота моста.")
        try:
            result = await exchange(self.client, bot, "ping:" + secrets.token_hex(12))
            text = result[3:] if result.startswith("ok:") else "Обнови мост на ПК."
        except BridgeFailure as exc:
            text = str(exc)
        await utils.answer(message, text, parse_mode=None)

    @loader.command()
    @loader.owner
    async def codex(self, message):
        """<вопрос> — отправить на ПК. Ответ виден всем участникам этого чата."""
        if not message.out or message.sender_id != self.tg_id or message.via_bot_id:
            return
        target = self.get("pc_bot")
        if not target:
            return await utils.answer(message, f"Напиши {self.get_prefix()}codexbind в личке с ботом моста.")
        question = (utils.get_args_raw(message) or "").strip()
        if not question:
            return await utils.answer(message, f"Пример: {self.get_prefix()}codex Как устроен lafix?")
        status = await utils.answer(message, "Codex · думаю…")
        try:
            reply = await ask_pc(self.client, target, question)
        except BridgeFailure as exc:
            return await utils.answer(status, str(exc), parse_mode=None)
        # Edit the exact command in place, keeping the chat, topic and reply chain.
        await status.edit(reply[:2000], parse_mode=None, link_preview=False)
        for i in range(2000, len(reply), 2000):
            await status.reply(reply[i:i + 2000], parse_mode=None, link_preview=False)
