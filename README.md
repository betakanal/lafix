<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
  <img src="assets/readme/hero-light.svg" alt="lafix" width="100%">
</picture>

<p align="center">
  <a href="https://t.me/lafixub"><img src="https://img.shields.io/badge/Channel-%40lafixub-5862c4?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Channel"></a>
  <a href="https://t.me/zewilar"><img src="https://img.shields.io/badge/Owner-%40zewilar-545a92?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Owner @zewilar"></a>
</p>

<p align="center"><a href="README_RU.md">Русский</a> · <a href="docs/guide.md">Guide</a> · <a href="CHANGELOG.md">Updates</a></p>

A modular Telegram userbot built with Python 3.10+ and Telethon.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/install-dark.svg">
  <img src="assets/readme/install-light.svg" alt="Installation" width="100%">
</picture>

Choose your system. Sign in with an [API ID and API hash](https://my.telegram.org/apps).

<details>
<summary><strong>Arch Linux</strong></summary>

```bash
sudo pacman -S --needed git python python-pip \
  base-devel ffmpeg file imagemagick
git clone https://github.com/betakanal/lafix.git
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

</details>

<details>
<summary><strong>Ubuntu / Debian</strong></summary>

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone https://github.com/betakanal/lafix.git
cd lafix
./install.sh
```

</details>

<details>
<summary><strong>Manual installation</strong></summary>

```bash
git clone https://github.com/betakanal/lafix.git
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

</details>

<details>
<summary><strong>Docker</strong></summary>

```bash
git clone https://github.com/betakanal/lafix.git
cd lafix
./docker.sh
```

</details>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/login-dark.svg">
  <img src="assets/readme/login-light.svg" alt="Login" width="100%">
</picture>

For browser login, run this from the lafix directory and open the terminal link on the same device.

```bash
.venv/bin/python -m heroku --web-login
```

Append `--root` when running as root. Saved sessions sign in automatically.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/commands-dark.svg">
  <img src="assets/readme/commands-light.svg" alt="Commands" width="100%">
</picture>

Replace `8` with your prefix. The default is a period.

| Command | Action |
|---|---|
| `8lafix` | Userbot details |
| `8info` | Device stats |
| `8ping` | Telegram latency |
| `8help` | Modules and commands |
| `8update` | Check for updates |
| `8changelog` | Update history |

For Docker updates, run `./docker.sh`.

[Security](docs/guide.md#security) · [Verification](docs/guide.md#verification) · [License and credits](docs/guide.md#license)

<p align="center"><strong>CopyLeft 2026</strong></p>
