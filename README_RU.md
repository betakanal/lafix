<img src="assets/hero-ru.svg" width="100%" alt="lafix · Модульный юзербот для Telegram">

<p align="center">
  <a href="#установка">Установка</a>　·　<a href="https://t.me/zewilar">@zewilar</a>　·　<a href="README.md">English</a>
</p>

lafix является поддерживаемым Telegram-юзерботом на базе актуальной ветки
[`coddrago/Heroku:beta`](https://github.com/coddrago/Heroku/tree/beta).
Пакет Python `heroku` и внутренние пространства имён базы данных сохранены для
совместимости с существующими модулями, сессиями и резервными копиями.

**Команды** · `8lafix` статистика · `8info` система · `8ping` задержка · `8help` модули

Замените `8` на свой префикс. По умолчанию используется точка.

`8lafix -split` отправляет три карточки отдельно. `8lafix -text` показывает версию без статистики. Значения собираются на устройстве, где запущен бот.

<a id="безопасность"></a>

<img src="assets/sections/security-ru.svg" width="100%" alt="Безопасность">

Сторонние модули выполняют Python-код с теми же системными и Telegram-правами,
что и lafix. Устанавливайте модули только от доверенных разработчиков. Команды
`.terminal` и `.eval` намеренно дают полный доступ владельца, поэтому их нельзя
разрешать другим пользователям.

<a id="требования"></a>

<img src="assets/sections/requirements-ru.svg" width="100%" alt="Требования">

- Python 3.10 или новее
- Git и FFmpeg
- Telegram `API_ID` и `API_HASH` с <https://my.telegram.org/apps>

<a id="установка"></a>

<img src="assets/sections/installation-ru.svg" width="100%" alt="Установка">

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

Ручная установка на других системах:

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m heroku
```

При запуске от `root` добавьте `--root`. Имя пакета `heroku` сохранено ради
совместимости модулей.

<a id="вход"></a>

**Вход** · `python -m heroku` входит из терминала (код по номеру или QR). Чтобы подключить юзербот через браузер на этом же компьютере, запустите `python -m heroku --web-login`: страница откроется по адресу `http://127.0.0.1:8080/?t=…` (ссылка печатается в терминале) и проведёт через API-данные, номер или QR, облачный пароль и юзернейм инлайн-бота. `--web-host` и `--web-port` меняют адрес; страница слушает localhost и защищена токеном из ссылки.

<a id="docker"></a>

<img src="assets/sections/docker.svg" width="100%" alt="Docker">

Требуется Docker Compose v2:

```bash
git clone --branch main https://github.com/betakanal/lafix.git lafix
cd lafix
./docker.sh
```

Код приложения находится в неизменяемом образе в `/app`. Сессии, конфигурация и
загруженные модули хранятся в томе `worker` в `/data`.

<a id="обновление"></a>

<img src="assets/sections/update-ru.svg" width="100%" alt="Обновление">

Для обычной установки используйте команду `.update` в Telegram. Обновление
применяется только как Git fast-forward: локальные изменения отслеживаемых файлов
и расходящиеся коммиты не удаляются.

В Docker встроенное обновление намеренно отключено. Для обновления исходников,
пересборки образа и перезапуска контейнера выполните:

```bash
./docker.sh
```

Пользователям старой версии lafix рекомендуется создать бэкап через `.backupall`
и один раз выполнить старую команду `.update -f` после публикации нового `main`.
При первом запуске lafix перенесёт корневые `ratko-*.session` и
`heroku-*.session` в каталог `sessions/` и продолжит читать оба формата.

<a id="проверка"></a>

<img src="assets/sections/verify-ru.svg" width="100%" alt="Проверка">

Безопасные команды, которые не подключаются к Telegram:

```bash
python -m compileall -q heroku
bash -n install.sh docker.sh banner.sh
git diff --check
```

<a id="лицензия"></a>

<img src="assets/sections/license-ru.svg" width="100%" alt="Лицензия">

lafix распространяется по лицензии [GNU AGPLv3](LICENSE) и основан на Heroku и
Hikka. Их copyright-уведомления и внутренние имена совместимости сохранены.
Спасибо Codrago, Hikari и разработчикам Telethon/herokutl.
