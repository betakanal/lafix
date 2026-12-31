"""Git revisions relevant to a running lafix installation."""

import re
import textwrap

# Optional plugins are installed separately. Built-in heroku/modules still ship with lafix.
_EXCLUDED = (
    "plugins/",
    "README.md", "README_RU.md", "CHANGELOG.md", "assets/readme/", "docs/",
)
_PATHS = tuple(f":(top,exclude){path}" for path in _EXCLUDED)


def bot_revisions(repo, revisions, *options):
    return repo.git.rev_list("--first-parent", *options, revisions, "--", *_PATHS)


_BRIDGE = "Lafix-History-Bridge: 2091c7e-v6"


def history_bridge(repo, current, remote):
    """Recognize only the two copies of the marked transition release."""
    local = repo.commit(current)
    if _BRIDGE not in local.message.splitlines() or len(local.parents) != 1:
        return None
    candidate = repo.git.log(
        "--first-parent", "-1", "--format=%H", "--fixed-strings",
        f"--grep={_BRIDGE}", f"{current}..{remote}",
    )
    if not candidate:
        return None
    other = repo.commit(candidate)
    if (
        local.message == other.message
        and local.tree == other.tree
        and len(other.parents) == 1
        and local.parents[0].tree == other.parents[0].tree
    ):
        return candidate
    return None


def pending_updates(repo, current, remote):
    commits = bot_revisions(repo, f"{current}..{remote}").splitlines()
    if commits and remote == "origin/main":
        bridge = history_bridge(repo, current, remote)
        if bridge and bridge in commits:
            return commits[:commits.index(bridge) + 1]
    return commits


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
