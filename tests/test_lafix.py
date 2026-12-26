import ast
from pathlib import Path
import unittest

from ruamel.yaml import YAML


ROOT = Path(__file__).resolve().parents[1] / "heroku"


class LafixTest(unittest.TestCase):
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
                text = cards["ratko"].format("✦", 6, 6, 6, "#abc")
                self.assertIn("lafix", text)
                self.assertIn("@zewilar", text)
                for key in ("rich_ratko_message", "rich_info_message"):
                    if key in cards:
                        rendered = cards[key].format(
                            platform="✦", version="6.6.6", build="#abc",
                            htl_version="2", layer=1, banner_url="logo.png",
                            me="Me", prefix="8", ping=15, uptime="1h", os="Linux",
                            python_ver="3.12", cpu_usage=5, ram_usage="128 MB",
                            branch="main", upd="OK",
                        )
                        self.assertIn("lafix", rendered)
                        self.assertIn("logo.png", rendered)
