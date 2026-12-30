"""Send explicit questions to a paired PC bot. No keys on the phone."""
from .. import loader, utils


@loader.tds
class CodexPCMod(loader.Module):
    """Мост к локальному Codex. Ответы приходят в личку с ботом."""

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
        await utils.answer(message, "Бот выбран. Ответы Codex будут приходить сюда.")

    @loader.command()
    @loader.owner
    async def codex(self, message):
        """<вопрос> — отправить на ПК. Ответ останется в личке с ботом."""
        if not message.out or message.sender_id != self.tg_id or message.via_bot_id:
            return
        target = self.get("pc_bot")
        if not target:
            return await utils.answer(message, f"Напиши {self.get_prefix()}codexbind в личке с ботом моста.")
        question = (utils.get_args_raw(message) or "").strip()
        if not question:
            return await utils.answer(message, f"Пример: {self.get_prefix()}codex Как устроен lafix?")
        if message.chat_id == target:
            return  # The bridge receives this message directly.
        await self.client.send_message(target, "/ask " + question, parse_mode=None, link_preview=False)
        await utils.answer(message, "Вопрос отправлен. Ответ придёт в личку с ботом.")
