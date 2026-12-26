import ast
from pathlib import Path
import unittest

from ruamel.yaml import YAML


ROOT = Path(__file__).resolve().parents[1] / "heroku"


class LafixTest(unittest.TestCase):
    def test_startup_badge(self):
        tree = ast.parse((ROOT / "utils/platform.py").read_text(encoding="utf8"))
        func = next(n for n in tree.body if getattr(n, "name", "") == "get_platform_emoji")
        namespace = {}
        exec(compile(ast.Module(body=[func], type_ignores=[]), "platform.py", "exec"), namespace)
        emoji = namespace["get_platform_emoji"]()
        self.assertEqual(emoji, '<tg-emoji emoji-id="5296736570609546643">✨</tg-emoji>')
        version = ast.parse((ROOT / "version.py").read_text(encoding="utf8"))
        number = next(ast.literal_eval(n.value) for n in version.body
                      if isinstance(n, ast.Assign) and n.targets[0].id == "__version__")
        self.assertEqual(number, (0, 1, 0))
        main = ast.parse((ROOT / "main.py").read_text(encoding="utf8"))
        badge = next(n for n in ast.walk(main) if getattr(n, "name", "") == "_badge")
        caption = next(n.value for n in ast.walk(badge)
                       if isinstance(n, ast.keyword) and n.arg == "caption")
        self.assertEqual(caption.func.value.values[0].value.splitlines()[0], "{} <b>{}</b>")

    def test_legacy_commands_remain_aliases(self):
        tree = ast.parse((ROOT / "modules/settings.py").read_text(encoding="utf8"))
        method = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.AsyncFunctionDef) and node.name == "lafixcmd")
        aliases = next(kw.value for kw in method.decorator_list[0].keywords
                       if kw.arg == "aliases")
        self.assertEqual(set(ast.literal_eval(aliases)), {"ratko", "heroku"})

    def test_cards_render_in_each_language(self):
        for path in (ROOT / "langpacks").glob("*.yml"):
            with self.subTest(language=path.stem):
                lines = path.read_text(encoding="utf8").splitlines()
                cards = YAML(typ="safe", pure=True).load("\n".join(
                    line for line in lines if line.startswith(
                        ("  ratko:", "  rich_ratko_message:", "  rich_info_message:")
                    )
                ))
                text = cards["ratko"].format("✦", 0, 1, 0, "#abc")
                self.assertEqual(text.splitlines()[0], "✦ <b>0.1.0</b>")
                self.assertIn("@zewilar", text)
                for key in ("rich_ratko_message", "rich_info_message"):
                    if key in cards:
                        rendered = cards[key].format(
                            platform="✦", version="0.1.0", build="#abc",
                            htl_version="2", layer=1, banner_url="logo.png",
                            me="Me", prefix="8", ping=15, uptime="1h", os="Linux",
                            python_ver="3.12", cpu_usage=5, ram_usage="128 MB",
                            branch="main", upd="OK", modules=23, arch="x86_64",
                            kernel="6.6.1", htl_ver="1.15.0", swap_usage="0 MB",
                        )
                        if key == "rich_ratko_message":
                            self.assertIn("<h1>✦ 0.1.0</h1>", rendered)
                        else:
                            self.assertIn("lafix", rendered)
                        self.assertIn("logo.png", rendered)
