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
    def test_info_article_and_fallback(self):
        from heroku.info_card import article, caption, tl

        data = dict(version="0.1.0", uptime=60, elapsed="0:01:00", modules=23,
                    ping="42.8 ms", owner="A & B", profile="tg://user?id=1",
                    prefix="<", build="—", commit=None, status="—",
                    os="Arch Linux", kernel="5.15", python="3.14", tl="1")
        with Image.open(cards.render(data, info=True)[0]) as image:
            self.assertEqual(image.size, (1080, 480))
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(image.getpixel((0, 0)), (31, 31, 37))
        rich = article(data, True, tl.InputPhoto(1, 2, b"ref"))
        self.assertEqual(rich.blocks[0].photo_id, rich.photos[0].id)
        self.assertEqual(len(rich.blocks), 3)
        self.assertEqual(rich.blocks[1].title.texts[0].document_id, 5296736570609546643)
        self.assertIn(b"Arch Linux", bytes(rich))
        self.assertIn(b"42.8 ms", bytes(article(data, False, None)))
        text = caption(data, True, include_metrics=True)
        self.assertIn("A &amp; B", text)
        self.assertIn("42.8 ms", text)

    async def test_custom_ping_media(self):
        import getpass
        import platform
        import random
        import time
        from urllib.parse import urlsplit

        tree = ast.parse(Path("heroku/modules/test.py").read_text(encoding="utf8"))
        ping = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)
                    and n.name == "ping")
        ping.decorator_list = []
        send = AsyncMock()
        utils = SimpleNamespace(
            get_args_raw=lambda m: "", answer=AsyncMock(), formatted_uptime=lambda: "1:00",
            get_platform_name=lambda: "Linux", escape_html=str,
            get_placeholders=AsyncMock(side_effect=lambda data, template: data),
            answer_with_media_fallback=send,
        )
        ns = dict(locals(), __package__="heroku.modules", logger=Mock(), Message=object, DEFAULT_PING="{ping}", LEGACY_PING="old",
                  lib_platform=platform)
        exec(compile(ast.Module([ping], []), "ping", "exec"), ns)
        config = dict(rich_mode=True, quote_media=True, ping_emoji="!", hint="",
                      custom_message="{ping}", invert_media=False)
        bot = SimpleNamespace(config=config, _allow_ping_banner=lambda: True, _db=SimpleNamespace(get=lambda *args: "ru"))
        for ext in ("mp4", "GIF?x=1"):
            url = config["banner_url"] = "https://example.org/banner." + ext
            await ns["ping"](bot, None)
            self.assertEqual(send.await_args.kwargs["file"], url)
            self.assertNotIn("rich_message", send.await_args.kwargs)
        from heroku.info_card import tl

        client = AsyncMock()
        message = SimpleNamespace(client=client, peer_id=1)
        utils.answer.return_value = message
        client.return_value = SimpleNamespace(document=tl.InputDocument(42, 3, b"ref"),
                                              photo=tl.InputPhoto(43, 5, b"ref"))
        for ext, block in (("mp4", tl.PageBlockVideo), ("gif", tl.PageBlockVideo),
                           ("png", tl.PageBlockPhoto)):
            config["banner_url"] = "https://example.org/ping." + ext
            await ns["ping"](bot, message)
            article = client.edit_rich_message.await_args.kwargs["rich_message"]
            self.assertIsInstance(article.blocks[0], block)
            self.assertIsInstance(article.blocks[1], tl.PageBlockTable)
            self.assertEqual(len(article.blocks[1].rows), 2)
            self.assertIn(b"1:00", bytes(article))
            self.assertIn("Пинг".encode(), bytes(article))
        self.assertEqual(client.edit_rich_message.await_count, 3)

        config["banner_url"] = None
        message.edit = AsyncMock()
        utils.run_sync = AsyncMock(return_value=b"card")
        await ns["ping"](bot, message)
        message.edit.assert_awaited_once_with("", file=b"card")
        self.assertEqual(client.edit_rich_message.await_count, 3)
        bot._allow_ping_banner = lambda: False
        bot._ping_text = AsyncMock()
        await ns["ping"](bot, message)
        bot._ping_text.assert_awaited_once()
        utils.run_sync.assert_awaited_once()
        self.assertEqual(client.edit_rich_message.await_count, 3)

    async def test_ping_window_and_text(self):
        from collections import deque
        import time

        source = Path("heroku/modules/test.py").read_text(encoding="utf8")
        module = ast.parse(source)
        methods = [node for node in ast.walk(module)
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.name in ("_allow_ping_banner", "_ping_text")]
        answer = AsyncMock()
        ns = dict(time=time, utils=SimpleNamespace(
            answer=answer, get_platform_emoji=lambda: '<tg-emoji emoji-id="5296736570609546643">✨</tg-emoji>'
        ), logger=Mock())
        exec(compile(ast.Module(methods, []), "ping", "exec"), ns)
        bot = SimpleNamespace(_ping_banners=deque(), config={"rich_mode": True})
        with patch.object(time, "monotonic", side_effect=[0, 1, 2, 3, 4, 59, 60, 60]):
            self.assertEqual([ns["_allow_ping_banner"](bot) for _ in range(8)],
                             [True]*5 + [False, True, False])
        await ns["_ping_text"](bot, None, 42, "1:00", True)
        self.assertIn("<table>", answer.await_args.kwargs["rich_message"])
        self.assertIn("5296736570609546643", answer.await_args.kwargs["rich_message"])
        answer.side_effect = [ValueError(), None]
        await ns["_ping_text"](bot, None, 42, "1:00", True)
        self.assertIn("<blockquote>", answer.await_args.args[1])
        self.assertIn("42 мс", answer.await_args.args[1])
        with Image.open(cards.ping_card(42, "1:00")) as image:
            self.assertEqual(image.size, (1120, 498))

    def test_cpu_ticks(self):
        start = Mock()
        start._asdict.return_value = dict(user=1, idle=5)
        end = Mock()
        with patch.object(cards.time, "sleep"), patch.object(
            cards.os, "getloadavg", side_effect=OSError, create=True
        ), patch.object(
            cards.psutil, "cpu_times", side_effect=[start, start, start, end, start, end]
        ):
            self.assertIsNone(cards._cpu_load())
            end._asdict.return_value = dict(user=1, idle=10)
            self.assertEqual(cards._cpu_load(), 0)
            end._asdict.return_value = dict(user=1.02, idle=9.98)
            self.assertEqual(cards._percent(cards._cpu_load()), "0.4%")
        with patch.object(cards.time, "sleep"), \
             patch.object(cards.os, "getloadavg", return_value=(1.6, 1.2, 1.0), create=True), \
             patch.object(cards.psutil, "cpu_times", return_value=start), \
             patch.object(cards.psutil, "cpu_count", return_value=8):
            self.assertEqual(cards._cpu_load(), 20.0)
        self.assertEqual(cards._percent(0.03), "<0.1%")

    def test_android_denied_proc_stat(self):
        with patch.object(cards.psutil, "cpu_times", side_effect=PermissionError), patch.object(
            cards.os, "getloadavg", return_value=(2, 1, 1), create=True
        ), patch.object(cards.psutil, "cpu_count", return_value=8), patch.object(
            cards.time, "CLOCK_BOOTTIME", 7, create=True
        ), patch.object(cards.time, "clock_gettime", return_value=9876, create=True):
            sample = cards.snapshot(".", 0, 10)
        self.assertEqual(sample["host_uptime"], 9876)
        self.assertEqual(cards._gauges(sample, True)[0][1:], (25, "Нагрузка · 1 мин"))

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
            mali.write_text("42")
            self.assertEqual(cards._gpu_load(root), (42, "Mali"))

    def test_missing_counters_and_long_platform_name(self):
        with patch.object(cards.psutil, "virtual_memory", side_effect=PermissionError), \
             patch.object(cards, "_gpu_load", return_value=(None, None)), \
             patch.object(cards.psutil, "cpu_times", side_effect=PermissionError), patch.object(
                 cards.os, "getloadavg", side_effect=OSError, create=True):
            sample = cards.snapshot(".", 0, 10)
        self.assertIsNone(sample["cpu"])
        self.assertIsNone(sample["ram"])
        self.assertIsNone(sample["gpu"])
        sample["os"] = "Long distribution name " * 10
        result, = cards.render(sample, ru=False)
        with Image.open(result) as img:
            self.assertEqual(img.size, (1080, 986))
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
                  version=SimpleNamespace(__version__=(0, 1, 0), branch="main", REPO_URL="https://github.com/betakanal/lafix"),
                  main=SimpleNamespace(BASE_PATH=path.parent))
        exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), ns)
        bot = SimpleNamespace(translator=None,
                              get_prefix=lambda: "8", allmodules=SimpleNamespace(modules=[1, 2], commands=["ping"]),
                              _db=Mock(get=Mock(return_value="ru")), config={"rich_mode": False})
        for args, expected in (("", 1), ("-split", 3), ("-text", 0)):
            client = SimpleNamespace(send_file=AsyncMock())
            msg = SimpleNamespace(out=True, delete=AsyncMock(), args=args,
                                  reply_to_msg_id=17, client=client, peer_id=123)
            await ns["lafixcmd"](bot, msg)
            self.assertEqual(client.send_file.await_count, expected)
            for call in client.send_file.await_args_list:
                self.assertEqual(call.kwargs["reply_to"], 17)
                if call.kwargs["caption"]:
                    self.assertIn("@zewilar", call.kwargs["caption"])
                    self.assertNotIn("Unknown strings", call.kwargs["caption"])
                with Image.open(call.args[1]) as img:
                    self.assertEqual(img.format, "PNG")
                    self.assertLessEqual(img.width / img.height, 2.25)
                    if not args:
                        self.assertEqual(img.size, (1080, 654))
                    img.verify()
        utils.answer.assert_awaited_once()

    def test_update_banner_and_article(self):
        from heroku.update_card import article

        data = dict(
            current="a" * 40, upcoming="b" * 40, count=2,
            changes=[("b" * 40, "New feature"), ("c" * 40, "Fix & clean")],
            branch="main",
        )
        image, = cards.render(data, ru=True, update=True)
        with Image.open(image) as img:
            self.assertEqual(img.size, (1080, 480))
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(img.getpixel((0, 0)), (31, 31, 37))
        rich = article(data, True)
        self.assertEqual(len(rich.blocks), 4)
        self.assertIn(b"aaaaaaaa", bytes(rich))
        self.assertIn(b"bbbbbbbb", bytes(rich))
        self.assertIn(b"Fix & clean", bytes(rich))
        same = dict(data, upcoming="a" * 40, count=0, changes=[])
        self.assertEqual(len(article(same, False).blocks), 1)

    def test_disk_when_gpu_missing_and_help_banner(self):
        from heroku.help_card import article as help_article
        from herokutl.tl import types as tl

        disk = SimpleNamespace(percent=42, used=10 * 2**30, total=25 * 2**30)
        stats = dict(
            cpu=12.5, ram=SimpleNamespace(percent=80, used=3*2**30, total=4*2**30),
            gpu=None, gpu_driver=None, disk=disk, threads=8,
        )
        gauges = cards._gauges(stats, True)
        self.assertEqual(gauges[2][0], "Диск")
        self.assertEqual(gauges[2][1], 42)
        self.assertIn("10.0 / 25.0 GiB", gauges[2][2])
        stats["gpu"] = 35
        stats["gpu_driver"] = "Mali"
        self.assertEqual(cards._gauges(stats, True)[2], ("GPU", 35, "Mali"))
        self.assertEqual(cards._module_count(1, True), "1 модуль загружено")
        self.assertEqual(cards._module_count(22, True), "22 модуля загружено")
        self.assertEqual(cards._module_count(25, True), "25 модулей загружено")

        image, = cards.render({"modules": 22}, ru=True, help_mode=True)
        with Image.open(image) as img:
            self.assertEqual(img.size, (1080, 480))
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(img.getpixel((0, 0)), (31, 31, 37))
        rich = help_article(
            '<tg-emoji emoji-id=5870772616305839506>👥</tg-emoji> <b>22 модулей доступно, 0 скрыто:</b>',
            [("Встроенные модули", [("Help", ["help", "helphide"])])],
            True,
            tl.InputPhoto(1, 2, b"ref"),
        )
        self.assertEqual(len(rich.blocks), 3)
        self.assertEqual(rich.blocks[2].title.text, "Встроенные модули")
        self.assertFalse(rich.blocks[2].open)
        self.assertIn(b"helphide", bytes(rich))
        self.assertIn("5296772128643787376",
                      Path("heroku/langpacks/ru.yml").read_text(encoding="utf8"))

    async def test_info_dashboard_shows_device(self):
        path = Path(__file__).resolve().parents[1] / "heroku/modules/heroku_info.py"
        func = next(n for n in ast.walk(ast.parse(path.read_text(encoding="utf8")))
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "_info_dashboard")
        func.decorator_list = []
        ns = dict(
            __package__="heroku.modules",
            utils=SimpleNamespace(
                get_args_raw=lambda m: m.args,
                get_topic=lambda m: 0,
                get_git_hash=lambda: "abcdef1234",
                get_platform_emoji=lambda: "✦",
                uptime=lambda: 5000,
                run_sync=asyncio.to_thread,
            ),
            version=SimpleNamespace(
                __version__=(0, 1, 0), REPO_URL="https://github.com/betakanal/lafix"
            ),
        )
        exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), ns)
        client = SimpleNamespace(send_file=AsyncMock())
        msg = SimpleNamespace(
            args="", out=True, reply_to_msg_id=17, client=client, peer_id=123,
            delete=AsyncMock(),
        )
        from ruamel.yaml import YAML

        ru = Path("heroku/langpacks/ru.yml").read_text(encoding="utf8")
        ratko = YAML(typ="safe", pure=True).load(
            next(line for line in ru.splitlines() if line.startswith("  ratko:"))
        )["ratko"]
        bot = SimpleNamespace(
            _db=Mock(get=Mock(return_value="ru")),
            strings={}, translator=Mock(getkey=lambda key: {"heroku.modules.settings.ratko": ratko}.get(key)),
            allmodules=SimpleNamespace(modules=[1, 2, 3]),
        )
        await ns["_info_dashboard"](bot, msg)
        client.send_file.assert_awaited_once()
        call = client.send_file.await_args
        self.assertEqual(call.kwargs["reply_to"], 17)
        self.assertIn("5296772128643787376", call.kwargs["caption"])
        with Image.open(call.args[1]) as img:
            self.assertEqual(img.size, (1080, 986))
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(img.getpixel((0, 0)), (31, 31, 37))
        msg.delete.assert_awaited_once()

    def test_system_banner_and_article(self):
        from heroku.info_card import system_article
        from herokutl.tl import types as tl

        data = dict(
            os="Arch Linux ARM", python_ver="3.14.10", cpu_usage="0.006",
            ram_usage="147.6 MB", platform="VDS", branch="main",
            build="<b><a href=\"https://github.com/betakanal/lafix/commit/abc\">#1826430</a></b>",
            upd="<b>Актуальная версия</b>", swap_usage="Swap is not configured on this system",
            me='<b><a href="tg://user?id=1">zevi</a></b>', version="<i>0.1.0</i>",
            prefix="«<code>8</code>»", ping=376.52, uptime="0:01:06",
            kernel="6.6.1-aarch64-ARCH", htl_ver="1.15.0", arch="aarch64",
            modules=23,
        )
        with Image.open(cards.system_card(data, True)) as img:
            self.assertEqual(img.size, (1080, 624))
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(img.getpixel((0, 0)), (31, 31, 37))
        with Image.open(cards.system_card(data, False)) as img:
            self.assertEqual(img.size, (1080, 624))
        rich = system_article(data, True, tl.InputPhoto(1, 2, b"ref"))
        self.assertEqual(len(rich.blocks), 2)
        self.assertIn(b"\xd0\xb4\xd0\xb0\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xb5", bytes(rich))
        self.assertNotIn(b"376.52", bytes(rich))
        self.assertEqual(len(rich.photos), 1)

    async def test_send_with_banner_uses_the_uploading_client(self):
        from heroku import info_card
        from heroku.utils import messages
        from herokutl.tl import types as tl

        client = SimpleNamespace(edit_rich_message=AsyncMock())
        target = SimpleNamespace(client=client, peer_id=123)
        photo = tl.InputPhoto(7, 8, b"ref")
        with patch.object(messages, "answer", AsyncMock(return_value=target)) as answer, \
             patch.object(info_card, "upload", AsyncMock(return_value=photo)) as upload:
            result = await info_card.send_with_banner(
                "message", b"png",
                lambda p: tl.InputRichMessage([], photos=[p]),
            )
        self.assertIs(result, target)
        upload.assert_awaited_once_with(client, 123, b"png")
        answer.assert_awaited_once_with("message", "…")
        client.edit_rich_message.assert_awaited_once()
        call = client.edit_rich_message.await_args
        self.assertEqual(call.args, (123, target))
        self.assertEqual(call.kwargs["rich_message"].photos, [photo])
