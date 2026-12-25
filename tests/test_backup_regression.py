import ast
import asyncio
import io
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import orjson


def archive(**entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as out:
        for name, data in entries.items():
            out.writestr(name, data)
    return stream.getvalue()


class BackupTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "heroku/modules/heroku_backup.py"
        tree = ast.parse(source.read_text(encoding="utf8"))
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        cls.bases = []
        cls.decorator_list = []
        cls.body = [node for node in cls.body if getattr(node, "name", "") in {
            "_read_modules", "_restore_all", "_apply_restore", "handler"
        }]
        for node in cls.body:
            if node.name == "handler":
                node.decorator_list = []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sleep = AsyncMock()
        self.topic = AsyncMock(return_value=None)
        ns = dict(globals(), main=SimpleNamespace(_atomic_write_text=Path.write_bytes),
                  loader=SimpleNamespace(LOADED_MODULES_PATH=self.root, StopLoop=RuntimeError),
                  logger=Mock(), asyncio=SimpleNamespace(sleep=self.sleep),
                  utils=SimpleNamespace(get_topic_id=self.topic))
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), "exec"), ns)
        self.bot = ns[cls.name]()

        class DB(dict):
            save = Mock(return_value=True)
            process_db_autofix = Mock(return_value=True)

        self.bot._db = DB(old={})

    def test_invalid_inner_zip_preserves_database(self):
        for data in (b"broken", archive(**{"db_mods.json": "[]"})):
            with self.assertRaises((ValueError, zipfile.BadZipFile)):
                self.bot._restore_all(archive(**{"db.json": "{}", "mods.zip": data}))
            self.assertEqual(self.bot._db, {"old": {}})
            self.bot._db.save.assert_not_called()

    def test_save_failure_rolls_back_files_and_database(self):
        path = self.root / "Example_1.py"
        path.write_bytes(b"old")
        self.bot._db.save.return_value = False
        with self.assertRaises(RuntimeError):
            self.bot._apply_restore({}, {}, {path.name: b"new", "Other_1.py": b"x"})
        self.assertEqual(path.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(self.bot._db, {"old": {}})

    def test_valid_archive(self):
        inner = archive(**{"db_mods.json": "{}", "Example_1.py": b"ok"})
        self.bot._restore_all(archive(**{"db.json": '{"New":{}}', "mods.zip": inner}))
        self.assertEqual(self.bot._db, {"New": {}, "LoaderMod": {"loaded_modules": {}}})
        self.assertEqual((self.root / "Example_1.py").read_bytes(), b"ok")

    def test_enable_after_disable_and_missing_topic_backoff(self):
        settings = dict(period="disabled", last_backup=1)
        self.bot.get = settings.get
        asyncio.run(self.bot.handler())
        self.topic.assert_not_awaited()
        settings["period"] = 3600
        asyncio.run(self.bot.handler())
        self.topic.assert_awaited_once()
        self.sleep.assert_awaited_once_with(60)
