"""Git revisions relevant to a running lafix installation."""

# Web login and shared assets are shipped with the bot. Only exclude documentation.
_DOCS = (
    "README.md", "README_RU.md", "CHANGELOG.md", "assets/readme/", "docs/",
)
_PATHS = tuple(f":(top,exclude){path}" for path in _DOCS)


def bot_revisions(repo, revisions, *options):
    return repo.git.rev_list("--first-parent", *options, revisions, "--", *_PATHS)


def update_target(repo, current, remote):
    return bot_revisions(repo, f"{current}..{remote}", "-1") or current
