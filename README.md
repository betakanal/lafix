<img src="assets/hero.svg" width="100%" alt="lafix · Modular Telegram userbot">

<p align="center">
  <a href="#installation">Installation</a>　·　<a href="https://t.me/zewilar">@zewilar</a>　·　<a href="README_RU.md">Русский</a>
</p>

lafix is a maintained Telegram userbot based on the current
[`coddrago/Heroku`](https://github.com/coddrago/Heroku/tree/beta) beta branch.
It keeps the `heroku` Python package and internal database namespaces so existing
modules, sessions and backups remain compatible.

**Commands** · `8lafix` device stats · `8info` system · `8ping` latency · `8help` modules

Replace `8` with your prefix. The default is a period.

`8lafix -split` sends three separate cards. `8lafix -text` shows the version without statistics. Measurements come from the machine running the bot.

<a id="security"></a>

<img src="assets/sections/security.svg" width="100%" alt="Security">

Third-party modules execute Python code with the same operating-system and
Telegram permissions as lafix. Install modules only from developers you trust.
Commands such as `.terminal` and `.eval` intentionally provide full owner-level
access and must never be granted to other users.

<a id="requirements"></a>

<img src="assets/sections/requirements.svg" width="100%" alt="Requirements">

- Python 3.10 or newer
- Git and FFmpeg
- Telegram `API_ID` and `API_HASH` from <https://my.telegram.org/apps>

<a id="installation"></a>

<img src="assets/sections/installation.svg" width="100%" alt="Installation">

<a id="arch-linux"></a>

<img src="assets/sections/arch.svg" width="100%" alt="Arch Linux">

```bash
sudo pacman -S --needed git python python-pip base-devel ffmpeg file imagemagick
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

<a id="ubuntu--debian"></a>

<img src="assets/sections/ubuntu.svg" width="100%" alt="Ubuntu / Debian">

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
./install.sh
```

Manual installation on other systems:

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

Root users must add `--root`. The package remains named `heroku` for module
compatibility.

<a id="login"></a>

**Login** · `python -m heroku` signs in from the terminal (phone code or QR). To connect through a browser on the same machine, run `python -m heroku --web-login`: the page opens at `http://127.0.0.1:8080/?t=…` (the link is printed in the terminal) and walks through API credentials, phone or QR, the 2FA password and the inline bot username. `--web-host` and `--web-port` change the address; the page is bound to localhost and protected by the token from the link.

<a id="docker"></a>

<img src="assets/sections/docker.svg" width="100%" alt="Docker">

Docker Compose v2 is required:

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
./docker.sh
```

Application code is stored in the immutable image under `/app`. Sessions,
configuration and downloaded modules are persisted in the `worker` volume under
`/data`.

<a id="updating"></a>

<img src="assets/sections/update.svg" width="100%" alt="Updating">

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

<a id="verification"></a>

<img src="assets/sections/verify.svg" width="100%" alt="Verification">

Safe checks that do not connect to Telegram:

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

<a id="license-and-credits"></a>

<img src="assets/sections/license.svg" width="100%" alt="License And Credits">

lafix is distributed under the [GNU AGPLv3](LICENSE). It is derived from Heroku
and Hikka; their copyright notices and internal compatibility names are retained.
Thanks to Codrago, Hikari and the Telethon/herokutl contributors.
