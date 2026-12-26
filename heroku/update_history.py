"""Git revisions relevant to a running lafix installation."""

import re
import textwrap

# Web login and shared assets are shipped with the bot. Only exclude documentation.
_DOCS = (
    "README.md", "README_RU.md", "CHANGELOG.md", "assets/readme/", "docs/",
)
_PATHS = tuple(f":(top,exclude){path}" for path in _DOCS)


def bot_revisions(repo, revisions, *options):
    return repo.git.rev_list("--first-parent", *options, revisions, "--", *_PATHS)


def update_target(repo, current, remote):
    return bot_revisions(repo, f"{current}..{remote}", "-1") or current


# Older releases used numbered placeholders as commit subjects.
_RELEASES = {
    "ab2975b68cbf3ba23e2050863098f32ee8d33025": "Правки сайта больше не вызывают обновление юзербота",
    "368dd4ba267d7258fc24b7fcf85cfe0b29b88b36": "Изменено оформление списка обновлений",
}


def change_summary(repo, sha):
    if sha in _RELEASES:
        return _RELEASES[sha]
    subject = repo.commit(sha).summary
    subject = re.sub(r"\[(skip ci|ci skip)\]", "", subject, flags=re.I)
    return textwrap.shorten(subject, width=90, placeholder="…") or "Обновление lafix"
