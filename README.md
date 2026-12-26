<p align="center">
  <a href="https://t.me/lafixub"><img src="https://img.shields.io/badge/Channel-%40lafixub-5862c4?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Channel"></a>
  <a href="https://t.me/zewilar"><img src="https://img.shields.io/badge/Owner-%40zewilar-545a92?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Owner @zewilar"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-5862c4?style=flat&labelColor=3c4279&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Powered%20by-Telethon-545a92?style=flat&labelColor=3c4279" alt="Telethon">
  <img src="https://img.shields.io/badge/Release-v0.1.0-5862c4?style=flat&labelColor=3c4279" alt="Release">
</p>

<p align="center">
  <a href="docs/guide.md#intro"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <img src="assets/readme/hero-light.svg" alt="lafix — modular Telegram userbot" width="840">
  </picture></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> · <a href="#login">Login</a> · <a href="#updating">Updating</a> · <a href="https://t.me/lafixub">Channel</a> · <a href="https://t.me/zewilar">@zewilar</a> · <a href="README_RU.md">Русский</a>
</p>

<a id="commands"></a>

<p align="center">
  <a href="docs/guide.md#commands"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/commands-dark.svg">
    <img src="assets/readme/commands-light.svg" alt="Commands" width="840">
  </picture></a>
</p>

<a id="security"></a>

<p align="center">
  <a href="docs/guide.md#security"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/security-dark.svg">
    <img src="assets/readme/security-light.svg" alt="Security" width="840">
  </picture></a>
</p>

<a id="requirements"></a>

<p align="center">
  <a href="docs/guide.md#requirements"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/requirements-dark.svg">
    <img src="assets/readme/requirements-light.svg" alt="Requirements" width="840">
  </picture></a>
</p>

<a id="installation"></a>

<p align="center">
  <a href="docs/guide.md#install"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/install-dark.svg">
    <img src="assets/readme/install-light.svg" alt="Installation" width="840">
  </picture></a>
</p>

<a id="arch-linux"></a>

<p align="center">
  <a href="docs/guide.md#arch"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/arch-dark.svg">
    <img src="assets/readme/arch-light.svg" alt="Arch Linux" width="840">
  </picture></a>
</p>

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

<p align="center">
  <a href="docs/guide.md#ubuntu"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ubuntu-dark.svg">
    <img src="assets/readme/ubuntu-light.svg" alt="Ubuntu / Debian" width="840">
  </picture></a>
</p>

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
./install.sh
```

<a id="manual-installation"></a>

<p align="center">
  <a href="docs/guide.md#manual"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/manual-dark.svg">
    <img src="assets/readme/manual-light.svg" alt="Manual installation" width="840">
  </picture></a>
</p>

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

<a id="login"></a>

<p align="center">
  <a href="docs/guide.md#login"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/login-dark.svg">
    <img src="assets/readme/login-light.svg" alt="Login" width="840">
  </picture></a>
</p>

<a id="docker"></a>

<p align="center">
  <a href="docs/guide.md#docker"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/docker-dark.svg">
    <img src="assets/readme/docker-light.svg" alt="Docker" width="840">
  </picture></a>
</p>

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
./docker.sh
```

<a id="updating"></a>

<p align="center">
  <a href="docs/guide.md#updating"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/updating-dark.svg">
    <img src="assets/readme/updating-light.svg" alt="Updating" width="840">
  </picture></a>
</p>

```bash
./docker.sh
```

<a id="verification"></a>

<p align="center">
  <a href="docs/guide.md#verification"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/verification-dark.svg">
    <img src="assets/readme/verification-light.svg" alt="Verification" width="840">
  </picture></a>
</p>

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

<a id="license-and-credits"></a>

<p align="center">
  <a href="docs/guide.md#license"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/license-dark.svg">
    <img src="assets/readme/license-light.svg" alt="License And Credits" width="840">
  </picture></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/wave-dark.svg">
    <img src="assets/readme/wave-light.svg" alt="" width="840">
  </picture>
</p>

<p align="center"><a href="https://github.com/betakanal/lafix">github.com/betakanal/lafix</a> · <a href="https://t.me/lafixub">t.me/lafixub</a></p>

<p align="center"><strong>CopyLeft 2026</strong></p>
