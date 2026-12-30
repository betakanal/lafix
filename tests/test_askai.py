import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


class AskTests(unittest.IsolatedAsyncioTestCase):
    def use_patch(self, mock):
        value = mock.start()
        self.addCleanup(mock.stop)
        return value

    def setUp(self):
        from heroku import main
        spec = importlib.util.spec_from_file_location(
            "heroku.modules.AskAI", Path(__file__).resolve().parents[1] / "plugins/AskAI.py")
        m = self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.bot = m.AskAIMod()
        self.bot.tg_id = 11
        self.msg = SimpleNamespace(out=True, sender_id=11, chat_id=1, via_bot_id=None,
                                   reply_to=None, is_reply=False, message="8ask hi", reply=AsyncMock())
        self.answer = self.use_patch(patch.object(m.utils, "answer", AsyncMock(return_value=self.msg)))
        self.use_patch(patch.object(m, "read_key", return_value="fake"))
        self.api = self.use_patch(patch.object(m, "request", AsyncMock(return_value=("ok", None))))

    async def test_context(self):
        await self.bot.ask(self.msg)
        await self.bot.ask(self.msg)
        self.assertEqual(len(self.api.await_args.args[2]), 3)
        self.msg.chat_id = 2
        await self.bot.ask(self.msg)
        self.assertEqual(len(self.api.await_args.args[2]), 1)
        await self.bot.askreset(self.msg)
        self.assertEqual(list(self.bot.history), [(1, None)])

    async def test_others(self):
        self.msg.sender_id = 23
        await self.bot.ask(self.msg)
        self.api.assert_not_awaited()

    async def test_reply(self):
        self.msg.is_reply = True
        self.msg.get_reply_message = AsyncMock(return_value=SimpleNamespace(raw_text="quoted"))
        self.api.return_value = ("🙂" * 2200, None)
        await self.bot.ask(self.msg)
        self.assertIn("quoted", self.api.await_args.args[2][-1]["content"])
        self.msg.reply.assert_awaited_once()

    async def test_timeout(self):
        self.api.side_effect = self.m.asyncio.TimeoutError
        await self.bot.ask(self.msg)
        self.assertFalse(self.bot.history)
        self.assertFalse(self.bot.busy)

    def test_parse(self):
        self.assertEqual(self.m.result_text({"output": [{"type":"reasoning"},
            {"type":"message","content":[{"type":"output_text","text":"ok"}]}]}), "ok")
