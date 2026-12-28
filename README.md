<p align="center">
  <a href="https://t.me/zewilar"><img src="https://img.shields.io/badge/Telegram-%40zewilar-545a92?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Telegram"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-5862c4?style=flat&labelColor=3c4279&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Powered%20by-Telethon-545a92?style=flat&labelColor=3c4279" alt="Telethon">
  <img src="https://img.shields.io/badge/Release-v0.1.0-5862c4?style=flat&labelColor=3c4279" alt="Release">
</p>

<p align="center">
  <img src="assets/logo-circle.png" alt="lafix logo" width="96">
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/readme/hero-mobile-dark.svg">
    <source media="(max-width: 600px)" srcset="assets/readme/hero-mobile-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <img src="assets/readme/hero-light.svg" alt="lafix — modular Telegram userbot" width="840">
  </picture>
</p>

<p align="center">
  <a href="#installation">Installation</a> · <a href="#login">Login</a> · <a href="#updating">Updating</a> · <a href="https://t.me/zewilar">@zewilar</a> · <a href="README_RU.md">Русский</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/intro-dark.svg">
    <img src="assets/readme/intro-light.svg" alt="lafix" width="840">
  </picture>
</p>

<a id="commands"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/commands-dark.svg">
    <img src="assets/readme/commands-light.svg" alt="Commands" width="840">
  </picture>
</p>

<a id="security"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/security-dark.svg">
    <img src="assets/readme/security-light.svg" alt="Security" width="840">
  </picture>
</p>

<a id="requirements"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/requirements-dark.svg">
    <img src="assets/readme/requirements-light.svg" alt="Requirements" width="840">
  </picture>
</p>

<a id="installation"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/install-dark.svg">
    <img src="assets/readme/install-light.svg" alt="Installation" width="840">
  </picture>
</p>

<a id="arch-linux"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/arch-dark.svg">
    <img src="assets/readme/arch-light.svg" alt="Arch Linux" width="840">
  </picture>
</p>

```bash
sudo pacman -S --needed \
  git python python-pip \
  base-devel ffmpeg file imagemagick
git clone --branch main \
  https://github.com/betakanal/lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install \
  -r requirements.txt
python -m heroku
```

<a id="ubuntu--debian"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ubuntu-dark.svg">
    <img src="assets/readme/ubuntu-light.svg" alt="Ubuntu / Debian" width="840">
  </picture>
</p>

```bash
sudo apt update
sudo apt install -y \
  git python3 python3-venv
git clone --branch main \
  https://github.com/betakanal/lafix
cd lafix
./install.sh
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/manual-dark.svg">
    <img src="assets/readme/manual-light.svg" alt="Manual installation on other systems" width="840">
  </picture>
</p>

```bash
git clone --branch main \
  https://github.com/betakanal/lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install \
  -r requirements.txt
python -m heroku
```

<a id="login"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/login-dark.svg">
    <img src="assets/readme/login-light.svg" alt="Login" width="840">
  </picture>
</p>

<a id="docker"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/docker-dark.svg">
    <img src="assets/readme/docker-light.svg" alt="Docker" width="840">
  </picture>
</p>

```bash
git clone --branch main \
  https://github.com/betakanal/lafix
cd lafix
./docker.sh
```

<a id="updating"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/updating-dark.svg">
    <img src="assets/readme/updating-light.svg" alt="Updating" width="840">
  </picture>
</p>

Before upgrading, run `8backupall` with your command prefix and save the archive. Then run `8update`. On first start, lafix moves local settings to `config-<id>.db` per account and keeps the original JSON as `config-<id>.json.migrated`. This snapshot only covers the migration date. Use `8backupall` for current backups. Redis stays separate.

```bash
./docker.sh
```

<a id="verification"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/verification-dark.svg">
    <img src="assets/readme/verification-light.svg" alt="Verification" width="840">
  </picture>
</p>

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

<a id="license-and-credits"></a>

<p align="center">
  <a href="https://github.com/unsidogandon/ratko"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/license-dark.svg">
    <img src="assets/readme/license-light.svg" alt="License And Credits · Also thanks ratko &lt;33" width="840">
  </picture></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/wave-dark.svg">
    <img src="assets/readme/wave-light.svg" alt="" width="840">
  </picture>
</p>

<p align="center"><a href="https://github.com/betakanal/lafix">github.com/betakanal/lafix</a></p>

<p align="center"><strong>CopyLeft 2026</strong></p>
