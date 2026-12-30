"""Send explicit questions to a paired PC bot. No keys on the phone."""
import asyncio
import base64
import secrets

from .. import loader, utils


async def ask_pc(client, bot, question):
    token = secrets.token_hex(12)
    encoded = base64.b64encode(question.encode()).decode()
    parts = [encoded[i:i + 208] for i in range(0, len(encoded), 208)]
    index = 0
    deadline = asyncio.get_running_loop().time() + 780
    while asyncio.get_running_loop().time() < deadline:
        query = f"pc:{token}:{index}:{len(parts)}:{parts[index]}"
        results = await client.inline_query(bot, query)
        data = [r.result.send_message.message for r in results]
        if not data or not all(part.startswith("PC:") for part in data):
            raise ValueError("invalid bridge reply")
        body = "".join(part[3:] for part in data)
        if body.startswith("ok:") and len(body) > 3:
            return body[3:]
        if body == "next" and index + 1 < len(parts):
            index += 1
        elif body == "wait":
            await asyncio.sleep(4)
        elif body == "busy":
            return "ПК занят. Повтори запрос позже."
        else:
            raise ValueError("bridge unavailable")
    raise asyncio.TimeoutError



@loader.tds
class CodexPCMod(loader.Module):
    """Мост к локальному Codex. Ответ публикуется в чате вызова."""

    strings = {"name": "CodexPC"}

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
        except Exception:
            return await utils.answer(status, "Нет ответа от ПК. Проверь мост, привязку и /setinline.")
        # Edit the exact command in place, keeping the chat, topic and reply chain.
        await status.edit(reply[:2000], parse_mode=None, link_preview=False)
        for i in range(2000, len(reply), 2000):
            await status.reply(reply[i:i + 2000], parse_mode=None, link_preview=False)
