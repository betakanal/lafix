<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/hero-dark.svg">
  <img src="assets/readme/ru/hero-light.svg" alt="lafix" width="100%">
</picture>

<p align="center">
  <a href="https://t.me/lafixub"><img src="https://img.shields.io/badge/Channel-%40lafixub-5862c4?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Channel"></a>
  <a href="https://t.me/zewilar"><img src="https://img.shields.io/badge/Owner-%40zewilar-545a92?style=flat&labelColor=3c4279&logo=telegram&logoColor=white" alt="Owner @zewilar"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="docs/guide-ru.md">Руководство</a> · <a href="CHANGELOG.md">Обновления</a></p>

Модульный юзербот для Telegram. Работает на Python 3.10+ и Telethon.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/install-dark.svg">
  <img src="assets/readme/ru/install-light.svg" alt="Установка" width="100%">
</picture>

Выберите систему. Для входа понадобятся [API ID и API hash](https://my.telegram.org/apps).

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
<summary><strong>Ручная установка</strong></summary>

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
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/login-dark.svg">
  <img src="assets/readme/ru/login-light.svg" alt="Вход" width="100%">
</picture>

Для входа в браузере запустите из папки lafix и откройте ссылку из терминала на том же устройстве.

```bash
.venv/bin/python -m heroku --web-login
```

При запуске от root добавьте `--root`. Если сессия сохранена, lafix запустится сразу.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/ru/commands-dark.svg">
  <img src="assets/readme/ru/commands-light.svg" alt="Команды" width="100%">
</picture>

Замените `8` на свой префикс. По умолчанию это точка.

| Команда | Действие |
|---|---|
| `8lafix` | О юзерботе |
| `8info` | Статистика устройства |
| `8ping` | Задержка Telegram |
| `8help` | Модули и команды |
| `8update` | Проверить обновления |
| `8changelog` | История обновлений |

В Docker для обновления используйте `./docker.sh`.

[Безопасность](docs/guide-ru.md#security) · [Проверка](docs/guide-ru.md#verification) · [Лицензия и авторы](docs/guide-ru.md#license)

<p align="center"><strong>CopyLeft 2026</strong></p>
