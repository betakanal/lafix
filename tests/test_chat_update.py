"""Exercise the Telegram update flow against a temporary offline Git remote."""
import ast
import asyncio
import contextlib
import logging
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import git
from git import GitCommandError, Repo

from heroku.update_history import change_summary, history_bridge, pending_updates, update_target


class UpdateTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.remote = root / "remote"
        self.local = root / "local"
        self.remote.mkdir()
        self.run_git("init", "-b", "main")
        self.commit("first")
        self.run_git("clone", "--quiet", str(self.remote), str(self.local))
        src = Path(__file__).resolve().parents[1] / "heroku/modules/updater.py"
        tree = ast.parse(src.read_text(encoding="utf8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "UpdaterMod")
        cls.bases = []
        cls.decorator_list = []
        cls.body = [n for n in cls.body if getattr(n, "name", "") in {
            "_target_ref", "_format_changelog", "_get_update_state", "update", "inline_update", "download_common"
        }]
        for n in cls.body:
            if n.name != "_target_ref":
                n.decorator_list = []
        self.answer = AsyncMock(side_effect=lambda message, text: message)
        ns = dict(globals(), NO_GIT=False, logger=logging.getLogger(__name__),
                  version=SimpleNamespace(__file__=str(self.local / "heroku/version.py")),
                  utils=SimpleNamespace(answer=self.answer, get_args_raw=lambda m: m if isinstance(m, str) else "",
                                        run_sync=asyncio.to_thread, escape_html=str))
        exec(compile("from __future__ import annotations\n" + ast.unparse(cls), str(src), "exec"), ns)
        self.bot = ns["UpdaterMod"]()
        self.bot.config = {"GIT_BRANCH": "main", "autoupdate": False}
        self.bot._git_fetch_backoff_until = float("inf")
        self.bot.inline = SimpleNamespace(init_complete=True, form=AsyncMock())
        self.bot.strings = {key: key for key in ("update_confirm", "btn_update", "cancel",
                            "already_current", "check_failed", "installing", "downloading")}
        self.bot.restart_common = AsyncMock()

    def run_git(self, *args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        *args], cwd=self.remote, check=True, capture_output=True)

    def commit(self, value):
        (self.remote / "version.txt").write_text(value)
        self.run_git("add", "version.txt")
        self.run_git("commit", "-m", value)

    async def test_update_checks_remote_then_waits_for_confirmation(self):
        self.commit("second")
        self.bot._update_article = AsyncMock(return_value="preview")
        client = SimpleNamespace(send_rich_message=AsyncMock())
        msg = SimpleNamespace(client=client, peer_id=123, reply_to_msg_id=17)
        await self.bot.update(msg)
        client.send_rich_message.assert_awaited_once_with(
            123, rich_message="preview", reply_to=17
        )
        self.bot.inline.form.assert_awaited_once()
        self.assertNotIn("rich_message", self.bot.inline.form.await_args.kwargs)
        button = self.bot.inline.form.await_args.kwargs["reply_markup"][0]
        path = self.local / "version.txt"
        self.assertEqual(path.read_text(), "first")
        await button["callback"]("confirmed")
        self.assertEqual(path.read_text(), "second")
        self.bot.restart_common.assert_awaited_once()

    async def test_rejected_preview_keeps_one_plain_confirmation(self):
        self.commit("Fix ping")
        self.bot._update_article = AsyncMock(return_value="preview")
        client = SimpleNamespace(send_rich_message=AsyncMock(
            side_effect=RuntimeError("RICH_MESSAGE_BLOCK_UNSUPPORTED")
        ))
        await self.bot.update(SimpleNamespace(client=client, peer_id=123, reply_to_msg_id=17))
        client.send_rich_message.assert_awaited_once()
        self.bot.inline.form.assert_awaited_once()
        form = self.bot.inline.form.await_args.kwargs
        self.assertNotIn("rich_message", form)
        self.assertIn("Fix ping", form["text"])
        self.assertEqual(form["reply_markup"][1]["action"], "close")
        self.answer.assert_not_awaited()
        self.bot.restart_common.assert_not_awaited()

    async def test_docs_and_optional_plugins_do_not_trigger_updates(self):
        for name in ("README.md", "README_RU.md", "assets/readme/ru/banner.svg",
                     "docs/index.html", "CHANGELOG.md", "plugins/Optional.py"):
            path = self.remote / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("docs")
            self.run_git("add", name)
            self.run_git("commit", "-m", "docs")
        current, latest, data = self.bot._get_update_state("main", True, True)
        self.assertEqual(current, latest)
        self.assertEqual(data["count"], 0)
        self.assertFalse(self.bot._get_update_state("main")[2])
        self.assertFalse(await self.bot.download_common())

        (self.remote / "README.md").write_text("mixed")
        self.run_git("add", "README.md")
        self.commit("second")
        _, build, data = self.bot._get_update_state("main", True, True)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["changes"], [(build, "second")])
        (self.remote / "README.md").write_text("more docs")
        self.run_git("commit", "-am", "docs")
        self.assertEqual(self.bot._get_update_state("main", True)[1], build)
        self.assertTrue(await self.bot.download_common())
        self.assertEqual((self.local / "version.txt").read_text(), "second")
        self.assertFalse(await self.bot.download_common())

    async def test_reworded_history(self):
        from heroku.update_history import _BRIDGE

        def release():
            (self.remote / "version.txt").write_text("bridge")
            self.run_git("commit", "-am", "transition", "-m", _BRIDGE)

        release()
        self.assertTrue(await self.bot.download_common())
        with Repo(self.local) as repo:
            old = repo.head.commit.hexsha
        data = self.local / "settings.json"
        data.write_text("preserve")
        self.run_git("checkout", "-b", "rewritten", "HEAD^")
        self.run_git("commit", "--amend", "-m", "renamed")
        release()
        self.run_git("branch", "-f", "main", "HEAD")
        _, latest, preview = self.bot._get_update_state("main", True, True)
        self.assertEqual(preview["count"], 1)
        self.assertTrue(await self.bot.download_common())
        with Repo(self.local) as repo:
            self.assertEqual(repo.head.commit.hexsha, latest)
            self.assertEqual(repo.commit(f"refs/lafix/backups/{old}").hexsha, old)
        self.assertFalse(await self.bot.download_common())
        self.run_git("checkout", "main")
        self.commit("next")
        self.assertTrue(await self.bot.download_common())
        self.assertEqual(data.read_text(), "preserve")
        self.assertEqual((self.local / "version.txt").read_text(), "next")

    async def test_changed_bridge_tree_rejected(self):
        from heroku.update_history import _BRIDGE

        (self.remote / "version.txt").write_text("first bridge")
        self.run_git("commit", "-am", "transition", "-m", _BRIDGE)
        self.run_git("checkout", "-b", "alternate", "HEAD^")
        (self.remote / "version.txt").write_text("different")
        self.run_git("commit", "-am", "transition", "-m", _BRIDGE)
        self.run_git("checkout", "main")
        self.assertTrue(await self.bot.download_common())
        self.run_git("checkout", "alternate")
        self.run_git("branch", "-f", "main", "HEAD")
        with self.assertRaisesRegex(RuntimeError, "diverged"):
            await self.bot.download_common()
        self.assertEqual((self.local / "version.txt").read_text(), "first bridge")

    async def test_update_preview(self):
        from heroku.update_card import article

        for i in range(11):
            self.commit(f"feature {i} [skip ci]")
        current, latest, data = self.bot._get_update_state("main", True, True)
        self.assertEqual(data["count"], 11)
        self.bot.strings["more"] = "+{}"
        _, _, notification = self.bot._get_update_state("main", True)
        self.assertIn("feature 10", notification)
        self.assertNotIn("[skip ci]", notification)
        self.assertEqual(len(data["changes"]), 10)
        self.assertEqual(data["changes"][-1][1], "feature 1")
        self.assertEqual(data["changes"][0], (latest, "feature 10"))
        preview = bytes(article(data, True))
        self.assertIn(current.encode(), preview)
        self.assertIn(latest.encode(), preview)
        self.assertIn("feature 10".encode(), preview)
        self.assertNotIn(b"[skip ci]", preview)
        self.bot._update_article = AsyncMock(side_effect=ValueError())
        await self.bot.update("")
        self.assertIn("feature 10", self.bot.inline.form.await_args.kwargs["text"])
        self.bot.restart_common.assert_not_awaited()

    async def test_current_version_does_not_restart(self):
        for args in ("", "-f"):
            await self.bot.update(args)
            self.answer.assert_awaited_with(args, "already_current")
        self.bot.inline.form.assert_not_awaited()
        self.bot.restart_common.assert_not_awaited()

    async def test_dirty_worktree_is_preserved(self):
        self.commit("second")
        path = self.local / "version.txt"
        path.write_text("local")
        with self.assertRaisesRegex(RuntimeError, "Tracked local changes"):
            await self.bot.download_common()
        self.assertEqual(path.read_text(), "local")
