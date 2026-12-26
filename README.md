<img src="assets/hero.svg" width="100%" alt="lafix · Modular Telegram userbot">

<p align="center">
  <a href="#installation">Installation</a>　·　<a href="https://t.me/zewilar">@zewilar</a>　·　<a href="README_RU.md">Русский</a>
</p>

lafix is a maintained Telegram userbot based on the current
[`coddrago/Heroku`](https://github.com/coddrago/Heroku/tree/beta) beta branch.
It keeps the `heroku` Python package and internal database namespaces so existing
modules, sessions and backups remain compatible.

**Commands** · `8lafix` version · `8info` system · `8ping` latency · `8help` modules

Replace `8` with your prefix. The default is a period.

## Security

Third-party modules execute Python code with the same operating-system and
Telegram permissions as lafix. Install modules only from developers you trust.
Commands such as `.terminal` and `.eval` intentionally provide full owner-level
access and must never be granted to other users.

## Requirements

- Python 3.10 or newer
- Git and FFmpeg
- Telegram `API_ID` and `API_HASH` from <https://my.telegram.org/apps>

## Installation

Download the Russian setup guide and open it in your browser · [Arch Linux ARM / Ubuntu / Docker](https://github.com/betakanal/ratko-upgrade/raw/refs/heads/main/docs/index.html)

### Arch Linux ARM

```bash
sudo pacman -S --needed git python python-pip base-devel ffmpeg file imagemagick
git clone --branch main https://github.com/betakanal/ratko-upgrade.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

### Ubuntu / Debian

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone --branch main https://github.com/betakanal/ratko-upgrade.git lafix
cd lafix
./install.sh
```

Manual installation on other systems:

```bash
git clone --branch main https://github.com/betakanal/ratko-upgrade.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

Root users must add `--root`. The package remains named `heroku` for module
compatibility.

## Docker

Docker Compose v2 is required:

```bash
git clone --branch main https://github.com/betakanal/ratko-upgrade.git lafix
cd lafix
./docker.sh
```

Application code is stored in the immutable image under `/app`. Sessions,
configuration and downloaded modules are persisted in the `worker` volume under
`/data`.

## Updating

For a regular installation, use `.update` in Telegram. Updates are accepted only
when they can be applied as a Git fast-forward; local tracked changes and
diverging commits are not deleted.

Docker installations intentionally disable the in-process updater. Update and
recreate the container with:

```bash
./docker.sh
```

Users of the older lafix release should create a `.backupall` backup and run its
existing `.update -f` once after the new `main` branch is published. On first
startup, lafix migrates root-level `ratko-*.session` and `heroku-*.session` files
into `sessions/` and continues to read both formats.

## Verification

Safe checks that do not connect to Telegram:

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

## License And Credits

lafix is distributed under the [GNU AGPLv3](LICENSE). It is derived from Heroku
and Hikka; their copyright notices and internal compatibility names are retained.
Thanks to Codrago, Hikari and the Telethon/herokutl contributors.
