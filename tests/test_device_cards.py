from pathlib import Path
import ast
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from heroku import device_cards as cards


class DashboardTest(unittest.IsolatedAsyncioTestCase):
    def test_missing_counters_and_long_platform_name(self):
        with patch.object(cards.psutil, "virtual_memory", side_effect=PermissionError), \
             patch.object(cards.psutil, "disk_usage", side_effect=OSError), \
             patch.object(cards.psutil, "cpu_percent", side_effect=PermissionError):
            sample = cards.snapshot(".", 0, 10)
        self.assertIsNone(sample["cpu"])
        self.assertIsNone(sample["ram"])
        self.assertIsNone(sample["disk"])
        sample["os"] = "Long distribution name " * 10
        result, = cards.render(sample, ru=False)
        with Image.open(result) as img:
            self.assertEqual(img.size, (1120, 1066))
            img.verify()

    async def test_local_render_and_delivery(self):
        path = Path(__file__).resolve().parents[1] / "heroku/modules/settings.py"
        func = next(n for n in ast.walk(ast.parse(path.read_text(encoding="utf8")))
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "lafixcmd")
        func.decorator_list = []
        utils = SimpleNamespace(
            get_git_hash=lambda: "abcdefg", get_platform_emoji=lambda: "star",
            get_args_raw=lambda msg: msg.args, uptime=lambda: 5000,
            run_sync=asyncio.to_thread, answer=AsyncMock()
        )
        ns = dict(__package__="heroku.modules", utils=utils, Message=object,
                  version=SimpleNamespace(__version__=(0, 1, 0)),
                  main=SimpleNamespace(BASE_PATH=path.parent))
        exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), ns)
        bot = SimpleNamespace(strings={"ratko": "{} {}.{}.{} {}"},
                              allmodules=SimpleNamespace(modules=[1, 2]),
                              _db=Mock(get=Mock(return_value="ru")), config={"rich_mode": False})
        for args, expected in (("", 1), ("-split", 3), ("-text", 0)):
            client = SimpleNamespace(send_file=AsyncMock())
            msg = SimpleNamespace(out=True, delete=AsyncMock(), args=args,
                                  reply_to_msg_id=17, client=client, peer_id=123)
            await ns["lafixcmd"](bot, msg)
            self.assertEqual(client.send_file.await_count, expected)
            for call in client.send_file.await_args_list:
                self.assertEqual(call.kwargs["reply_to"], 17)
                with Image.open(call.args[1]) as img:
                    self.assertEqual(img.format, "PNG")
                    img.verify()
        utils.answer.assert_awaited_once()
