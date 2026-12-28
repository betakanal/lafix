import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


class AccountMigrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_accounts_survive_restart(self):
        from heroku import main, database

        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "BASE_PATH", Path(folder)
        ), patch.object(main, "get_config_key", return_value=None), patch.object(
            os, "environ", dict(os.environ, REDIS_URL="")
        ), patch.object(database, "register_exit_flusher"):
            root = Path(folder)
            for account in (11, 12):
                data = {
                    "heroku.main": {"command_prefix": "8"},
                    "LoaderMod": {"loaded_modules": {"A": "local"}},
                    "settings": {"emoji": "💜", "nested": [None, True, account]},
                    "Empty": {},
                }
                (root / f"config-{account}.json").write_text(json.dumps(data), "utf8")
            for account in (11, 12, 11, 12):
                db = database.Database(SimpleNamespace(tg_id=account))
                try:
                    await db.init()
                    backup = root / f"config-{account}.json.migrated"
                    self.assertEqual(dict(db), json.loads(backup.read_text("utf8")))
                    self.assertEqual(db["settings"]["nested"][-1], account)
                finally:
                    db.close()
