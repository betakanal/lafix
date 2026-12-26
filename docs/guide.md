<a id="intro"></a>

## lafix

lafix is a maintained Telegram userbot based on the current coddrago/Heroku beta branch. It keeps the heroku Python package and internal database namespaces so existing modules, sessions and backups remain compatible.

<a id="commands"></a>

## Commands

- 8lafix — userbot details
- 8info — device stats
- 8ping — latency
- 8help — modules

Replace 8 with your prefix. The default is a period. 8lafix -split sends three separate cards. 8lafix -text shows the version without statistics. Measurements come from the machine running the bot.

<a id="security"></a>

## Security

Third-party modules execute Python code with the same operating-system and Telegram permissions as lafix. Install modules only from developers you trust. Commands such as .terminal and .eval intentionally provide full owner-level access and must never be granted to other users.

<a id="requirements"></a>

## Requirements

- Python 3.10 or newer
- Git and FFmpeg
- Telegram API_ID and API_HASH from [my.telegram.org/apps](https://my.telegram.org/apps)

<a id="install"></a>

## Installation

Root users must add --root. The package remains named heroku for module compatibility.

<a id="arch"></a>

## Arch Linux

Install dependencies with pacman, clone the repository and start lafix.

<a id="ubuntu"></a>

## Ubuntu / Debian

Install dependencies with apt and run the installer script.

<a id="manual"></a>

## Manual installation

For any other system with Python 3.10+, Git and FFmpeg.

<a id="login"></a>

## Login

python -m heroku signs in from the terminal (phone code or QR). To connect through a browser on the same machine, run python -m heroku --web-login: the page opens at http://127.0.0.1:8080/?t=… (the link is printed in the terminal) and walks through API credentials, phone or QR, the 2FA password and the inline bot username. --web-host and --web-port change the address; the page is bound to localhost and protected by the token from the link.

<a id="docker"></a>

## Docker

Docker Compose v2 is required. Application code is stored in the immutable image under /app. Sessions, configuration and downloaded modules are persisted in the worker volume under /data.

<a id="updating"></a>

## Updating

For a regular installation, use .update in Telegram. Updates are accepted only when they can be applied as a Git fast-forward; local tracked changes and diverging commits are not deleted. Docker installations intentionally disable the in-process updater. Update the sources, rebuild the image and recreate the container with ./docker.sh. Users of the older lafix release should create a .backupall backup and run its existing .update -f once after the new main branch is published. On first startup, lafix migrates root-level ratko-*.session and heroku-*.session files into sessions/ and continues to read both formats.

<a id="verification"></a>

## Verification

Safe checks that do not connect to Telegram:

<a id="license"></a>

## License And Credits

lafix is distributed under the GNU AGPLv3. It is derived from Heroku and Hikka; their copyright notices and internal compatibility names are retained. Thanks to Codrago, Hikari and the Telethon/herokutl contributors.
