from pathlib import Path
import ast
import asyncio
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from heroku import device_cards as cards


class DashboardTest(unittest.IsolatedAsyncioTestCase):
    def test_cpu_ticks(self):
        start = Mock()
        start._asdict.return_value = dict(user=1, idle=5)
        end = Mock()
        with patch.object(cards.time, "sleep"), patch.object(
            cards.psutil, "cpu_times", side_effect=[start, start, start, end, start, end]
        ):
            self.assertIsNone(cards._cpu_load())
            end._asdict.return_value = dict(user=1, idle=10)
            self.assertEqual(cards._cpu_load(), 0)
            end._asdict.return_value = dict(user=1.02, idle=9.98)
            self.assertEqual(cards._percent(cards._cpu_load()), "0.4%")
        self.assertEqual(cards._percent(0.03), "<0.1%")

    def test_gpu_driver_counters(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(cards._gpu_load(root), (None, None))
            ged = root / "kernel/ged/hal/gpu_utilization"
            ged.parent.mkdir(parents=True)
            ged.write_text("27 0 73")
            self.assertEqual(cards._gpu_load(root), (27, "MediaTek"))
            ged.write_text("0 0 100")
            self.assertEqual(cards._gpu_load(root), (0, "MediaTek"))
            ged.write_text("invalid")
            busy = root / "class/kgsl/kgsl-3d0/gpubusy"
            busy.parent.mkdir(parents=True)
            busy.write_text("40 100")
            self.assertEqual(cards._gpu_load(root), (40, "Adreno"))
            busy.write_text("0 0")
            self.assertEqual(cards._gpu_load(root), (None, None))
            mali = root / "class/devfreq/13000000.mali/load"
            mali.parent.mkdir(parents=True)
            mali.write_text("33% @ 800MHz")
            self.assertEqual(cards._gpu_load(root), (33, "Mali"))

    def test_missing_counters_and_long_platform_name(self):
        with patch.object(cards.psutil, "virtual_memory", side_effect=PermissionError), \
             patch.object(cards, "_gpu_load", return_value=(None, None)), \
             patch.object(cards.psutil, "cpu_times", side_effect=PermissionError):
            sample = cards.snapshot(".", 0, 10)
        self.assertIsNone(sample["cpu"])
        self.assertIsNone(sample["ram"])
        self.assertIsNone(sample["gpu"])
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
                  version=SimpleNamespace(__version__=(0, 1, 0), REPO_URL="https://github.com/betakanal/lafix"),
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
