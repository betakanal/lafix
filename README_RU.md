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
    <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/readme/ru/hero-mobile-dark.svg">
    <source media="(max-width: 600px)" srcset="assets/readme/ru/hero-mobile-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/hero-dark.svg">
    <img src="assets/readme/ru/hero-light.svg" alt="lafix — модульный юзербот для Telegram" width="840">
  </picture>
</p>

<p align="center">
  <a href="#установка">Установка</a> · <a href="#вход">Вход</a> · <a href="#обновление">Обновление</a> · <a href="https://t.me/zewilar">@zewilar</a> · <a href="README.md">English</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/intro-dark.svg">
    <img src="assets/readme/ru/intro-light.svg" alt="lafix" width="840">
  </picture>
</p>

<a id="команды"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/commands-dark.svg">
    <img src="assets/readme/ru/commands-light.svg" alt="Команды" width="840">
  </picture>
</p>

<a id="безопасность"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/security-dark.svg">
    <img src="assets/readme/ru/security-light.svg" alt="Безопасность" width="840">
  </picture>
</p>

<a id="требования"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/requirements-dark.svg">
    <img src="assets/readme/ru/requirements-light.svg" alt="Требования" width="840">
  </picture>
</p>

<a id="установка"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/install-dark.svg">
    <img src="assets/readme/ru/install-light.svg" alt="Установка" width="840">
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
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/manual-dark.svg">
    <img src="assets/readme/ru/manual-light.svg" alt="Ручная установка на других системах" width="840">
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

<a id="вход"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/login-dark.svg">
    <img src="assets/readme/ru/login-light.svg" alt="Вход" width="840">
  </picture>
</p>

<a id="docker"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/docker-dark.svg">
    <img src="assets/readme/ru/docker-light.svg" alt="Docker" width="840">
  </picture>
</p>

```bash
git clone --branch main \
  https://github.com/betakanal/lafix
cd lafix
./docker.sh
```

<a id="обновление"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/updating-dark.svg">
    <img src="assets/readme/ru/updating-light.svg" alt="Обновление" width="840">
  </picture>
</p>

Перед первым обновлением выполни `8backupall` со своим префиксом и сохрани архив. Затем запусти `8update`. При первом запуске lafix перенесёт локальные настройки каждого аккаунта в `config-<id>.db` и сохранит исходный JSON как `config-<id>.json.migrated`. Эта копия отражает момент перехода. Для свежего бэкапа используй `8backupall`. Redis остаётся отдельным хранилищем.

```bash
./docker.sh
```

<a id="проверка"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/verification-dark.svg">
    <img src="assets/readme/ru/verification-light.svg" alt="Проверка" width="840">
  </picture>
</p>

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

<a id="лицензия"></a>

<p align="center">
  <a href="https://github.com/unsidogandon/ratko"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/license-dark.svg">
    <img src="assets/readme/ru/license-light.svg" alt="Лицензия · Ещё спасибо ratko &lt;33" width="840">
  </picture></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/wave-dark.svg">
    <img src="assets/readme/ru/wave-light.svg" alt="" width="840">
  </picture>
</p>

<p align="center"><a href="https://github.com/betakanal/lafix">github.com/betakanal/lafix</a></p>

<p align="center"><strong>CopyLeft 2026</strong></p>
