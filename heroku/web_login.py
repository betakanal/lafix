"""Local web login wizard: authorizes the userbot through a browser page."""

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import sys
import webbrowser
from pathlib import Path

from aiohttp import web
from herokutl import utils as tl_utils
from herokutl.errors import (
    ApiIdInvalidError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeEmptyError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
)
from herokutl.sessions import MemorySession
from herokutl.tl.functions.account import GetPasswordRequest

from .qr import QRCode

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
PORT_SCAN = 25
QR_REQUEST_TIMEOUT = 30
DONE_DELAY = 0.5
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BROWSER_DISABLE_ENV = "LAFIX_NO_BROWSER"


class LoginError(Exception):
    """User-facing login failure shown on the page."""


def qr_svg(url: str) -> str:
    """Return the QR code for ``url`` as an SVG data URI."""
    code = QRCode(border=4)
    code.add_data(url)
    code.make()
    matrix = code.get_matrix()
    size = len(matrix)
    runs = []
    for y, row in enumerate(matrix):
        x = 0
        while x < size:
            if not row[x]:
                x += 1
                continue
            start = x
            while x < size and row[x]:
                x += 1
            runs.append(f"M{start} {y}h{x - start}v1h{start - x}z")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}"'
        ' shape-rendering="crispEdges">'
        f'<rect width="{size}" height="{size}" fill="#ffffff"/>'
        f'<path d="{"".join(runs)}" fill="#100e19"/></svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _url_host(host: str) -> str:
    if host in ("0.0.0.0", "::", ""):
        return "127.0.0.1"
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


def _browser_allowed(host: str) -> bool:
    if os.environ.get(BROWSER_DISABLE_ENV):
        return False
    if host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "::"):
        return False
    if sys.platform.startswith("linux") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return False
    return True


class WebLoginWizard:
    """State machine behind the local login page."""

    def __init__(self, heroku):
        self.heroku = heroku
        self.client = None
        self.client_factory = None
        self.step = "api" if getattr(heroku, "api_token", None) is None else "phone"
        self.error = None
        self.phone = None
        self.qr_image = None
        self.qr_login_obj = None
        self._qr_task = None
        self.password_hint = ""
        self.bot_suggestion = ""
        self.db = None
        self.me = None
        self.done_event = asyncio.Event()

    # -- state ---------------------------------------------------------

    def state(self) -> dict:
        token = getattr(self.heroku, "api_token", None)
        me = self.me
        return {
            "step": self.step,
            "error": self.error,
            "api_id": getattr(token, "ID", None),
            "phone": self.phone or "",
            "qr": self.qr_image,
            "password_hint": self.password_hint or "",
            "bot_suggestion": self.bot_suggestion or "",
            "user": None
            if me is None
            else {
                "id": getattr(me, "id", None),
                "name": " ".join(
                    part
                    for part in (
                        getattr(me, "first_name", "") or "",
                        getattr(me, "last_name", "") or "",
                    )
                    if part
                ),
                "username": getattr(me, "username", None),
            },
            "done": self.step == "done",
        }

    def _complete(self) -> None:
        self.step = "done"
        self.error = None
        self.qr_image = None
        self.qr_login_obj = None
        self._stop_qr()
        asyncio.get_running_loop().call_later(DONE_DELAY, self.done_event.set)

    def _fail(self, message: str) -> None:
        self.error = message

    # -- telegram client ----------------------------------------------

    def _new_client(self):
        if self.client_factory is not None:
            return self.client_factory()

        from . import main as main_module

        token = getattr(self.heroku, "api_token", None)
        if token is None:
            raise LoginError("Сначала сохраните API ID и API hash.")

        return main_module.CustomTelegramClient(
            MemorySession(),
            token.ID,
            token.HASH,
            connection=self.heroku.conn,
            proxy=self.heroku.proxy,
            connection_retries=None,
            device_model=main_module.get_app_name(),
            system_version=main_module.generate_random_system_version(),
            app_version=".".join(map(str, main_module.__version__)) + " x64",
            lang_code="en",
            system_lang_code="en-US",
        )

    async def _ensure_client(self):
        if self.client is None:
            self.client = self._new_client()
            self._connected = False

        if not getattr(self, "_connected", False) or not self.client.is_connected():
            await self.client.connect()
            self._connected = True

        return self.client

    async def close(self) -> None:
        self._stop_qr()
        client, self.client = self.client, None
        self._connected = False
        if client is not None:
            try:
                if client.is_connected():
                    await client.disconnect()
            except Exception:
                logger.debug("Unable to disconnect login client", exc_info=True)

    # -- api credentials ----------------------------------------------

    async def edit_api(self, error=None) -> None:
        if self.step not in {"api", "phone", "qr", "code", "password"}:
            raise LoginError("Аккаунт уже подключён.")
        self.step = "api"
        self.error = error
        self.phone = self.qr_image = None
        self.password_hint = ""
        await self.close()

    async def _api_rejected(self):
        reason = "Telegram отклонил API ID или API hash. Проверьте оба значения в одном приложении на my.telegram.org."
        await self.edit_api(reason)
        raise LoginError(reason)

    async def submit_api(self, raw_id, raw_hash) -> None:
        self.error = None
        try:
            api_id = int(str(raw_id).strip())
        except (TypeError, ValueError):
            raise LoginError("API ID должен быть числом")

        api_hash = str(raw_hash or "").strip().lower()
        if api_id <= 0:
            raise LoginError("API ID должен быть положительным числом")
        if len(api_hash) != 32 or any(ch not in "0123456789abcdef" for ch in api_hash):
            raise LoginError("API hash — 32 символа (цифры и буквы a–f)")

        from . import main as main_module

        await self.edit_api()
        if not main_module.save_config_key("api_id", api_id) or not main_module.save_config_key("api_hash", api_hash):
            raise LoginError("Не удалось сохранить API-данные")
        self.heroku._get_api_token()
        if getattr(self.heroku, "api_token", None) is None:
            raise LoginError("Не удалось сохранить API-данные")

        self.step = "phone"

    # -- phone / code / password --------------------------------------

    async def submit_phone(self, raw) -> None:
        self.error = None
        phone = tl_utils.parse_phone(raw or "")
        if not phone or len(phone) < 7:
            raise LoginError("Неверный формат номера. Пример: +7 999 123-45-67")

        self._stop_qr()
        self.qr_image = None
        try:
            client = await self._ensure_client()
            await client.send_code_request(phone)
        except PhoneNumberInvalidError:
            raise LoginError(
                "Telegram не принял этот номер. Проверьте формат и код страны."
            )
        except PhoneNumberBannedError:
            raise LoginError("Этот номер заблокирован в Telegram.")
        except ApiIdInvalidError:
            await self._api_rejected()
        except FloodWaitError as exc:
            raise LoginError(
                f"Слишком много попыток. Попробуйте через {exc.seconds} сек."
            )

        self.phone = phone
        self.step = "code"

    async def resend_code(self) -> None:
        self.error = None
        if not self.phone:
            self.step = "phone"
            raise LoginError("Сначала укажите номер телефона")
        await self.submit_phone(self.phone)

    async def submit_code(self, raw) -> None:
        self.error = None
        code = re.sub(r"\D", "", str(raw or ""))
        if not code:
            raise LoginError("Введите код из Telegram")
        if self.client is None or not self.phone:
            self.step = "phone"
            raise LoginError("Сначала укажите номер телефона")

        try:
            await self.client.sign_in(phone=self.phone, code=code)
        except SessionPasswordNeededError:
            await self._password_step()
        except PhoneCodeInvalidError:
            raise LoginError("Неверный код. Попробуйте ещё раз.")
        except PhoneCodeEmptyError:
            raise LoginError("Введите код из Telegram")
        except PhoneCodeExpiredError:
            raise LoginError("Код устарел — нажмите «Отправить ещё раз».")
        except FloodWaitError as exc:
            raise LoginError(
                f"Слишком много попыток. Попробуйте через {exc.seconds} сек."
            )
        else:
            await self._after_login()

    async def _password_step(self) -> None:
        self.password_hint = ""
        try:
            password = await self.client(GetPasswordRequest())
            self.password_hint = getattr(password, "hint", "") or ""
        except Exception:
            logger.debug("Unable to read the 2FA hint", exc_info=True)
        self.error = None
        self.step = "password"

    async def submit_password(self, raw) -> None:
        self.error = None
        password = str(raw or "")
        if not password:
            raise LoginError("Введите пароль")
        if self.client is None:
            self.step = "phone"
            raise LoginError("Сессия входа потеряна — начните заново")

        try:
            await self.client.sign_in(password=password)
        except PasswordHashInvalidError:
            raise LoginError("Неверный пароль. Попробуйте ещё раз.")
        except FloodWaitError as exc:
            raise LoginError(
                f"Слишком много попыток. Попробуйте через {exc.seconds} сек."
            )
        else:
            await self._after_login()

    # -- QR ------------------------------------------------------------

    def _stop_qr(self) -> None:
        self.qr_login_obj = None
        task, self._qr_task = self._qr_task, None
        if task is None or task.done():
            return
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        if task is not current:
            task.cancel()

    async def start_qr(self) -> None:
        self.error = None
        self._stop_qr()
        try:
            client = await asyncio.wait_for(self._ensure_client(), QR_REQUEST_TIMEOUT)
            qr_login = await asyncio.wait_for(client.qr_login(), QR_REQUEST_TIMEOUT)
        except LoginError:
            raise
        except ApiIdInvalidError:
            await self._api_rejected()
        except (asyncio.TimeoutError, OSError):
            raise LoginError("Нет связи с Telegram. Проверьте подключение и повторите запрос QR-кода.")
        except FloodWaitError as exc:
            raise LoginError(
                f"Слишком много попыток. Попробуйте через {exc.seconds} сек."
            )
        except Exception as exc:
            reason = type(exc).__name__
            logger.warning("Unable to start QR login: %s", reason)
            raise LoginError(f"Не удалось получить QR-код ({reason}). Попробуйте ещё раз.")

        self.qr_login_obj = qr_login
        self.qr_image = qr_svg(qr_login.url)
        self.step = "qr"
        self._qr_task = asyncio.create_task(self._qr_loop(qr_login))

    async def cancel_qr(self) -> None:
        self._stop_qr()
        self.qr_image = None
        if self.step == "qr":
            self.step = "phone"

    async def _qr_loop(self, qr_login) -> None:
        try:
            while self.qr_login_obj is qr_login and self.step == "qr":
                try:
                    # HerokuTL uses the expiry supplied by Telegram by default.
                    await qr_login.wait()
                except asyncio.TimeoutError:
                    if self.qr_login_obj is not qr_login or self.step != "qr":
                        return
                    await asyncio.wait_for(qr_login.recreate(), QR_REQUEST_TIMEOUT)
                    if self.qr_login_obj is qr_login:
                        self.qr_image = qr_svg(qr_login.url)
                    continue

                if self.qr_login_obj is not qr_login:
                    return
                self.qr_image = None
                self.qr_login_obj = None
                await self._after_login()
                return
        except ApiIdInvalidError:
            if self.qr_login_obj is qr_login:
                await self.edit_api("Telegram отклонил API ID или API hash. Проверьте оба значения.")
        except SessionPasswordNeededError:
            self.qr_image = None
            self.qr_login_obj = None
            if self.step == "qr":
                await self._password_step()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("QR login failed: %s", exc)
            if self.step == "qr":
                self.qr_image = None
                self.qr_login_obj = None
                self.step = "phone"
                self._fail("QR-вход не удался. Попробуйте войти по номеру телефона.")

    # -- after login: inline bot ---------------------------------------

    async def _after_login(self) -> None:
        from . import database
        from . import main as main_module

        self._stop_qr()
        self.qr_image = None
        client = self.client
        me = await client.get_me()
        if me is None:
            self.step = "phone"
            raise LoginError("Не удалось получить данные аккаунта. Попробуйте ещё раз.")

        telegram_id = me.id
        client._tg_id = telegram_id
        client.tg_id = telegram_id
        client.id = telegram_id
        client.hikka_me = me
        client.heroku_me = me
        try:
            main_module.register_secret(main_module.StringSession.save(client.session))
            main_module.register_secret(getattr(me, "phone", None))
        except Exception:
            logger.debug("Unable to register session secrets", exc_info=True)

        self.me = me
        self.password_hint = ""
        self.db = database.Database(client)
        await self.db.init()
        try:
            existing = self.db.get("heroku.inline", "custom_bot", False)
        except Exception:
            existing = False

        self.error = None
        if existing:
            self._complete()
        else:
            self.bot_suggestion = main_module.generate_inline_bot_username()
            self.step = "bot"

    async def submit_bot(self, raw) -> None:
        from . import main as main_module

        self.error = None
        username = main_module.normalize_inline_bot_username(str(raw or ""))
        if not username:
            raise LoginError(
                "Неверный юзернейм: 5–32 символа, только латиница, цифры и «_»,"
                " начинается с буквы и заканчивается на «bot»."
            )
        if self.client is None or self.db is None:
            self.step = "phone"
            raise LoginError("Сессия входа потеряна — начните заново")

        try:
            free = await self.heroku._check_bot(self.client, username)
        except Exception:
            logger.warning("Inline bot check failed", exc_info=True)
            raise LoginError(
                "Не удалось проверить юзернейм через @BotFather. Попробуйте ещё раз."
            )
        if not free:
            raise LoginError("Этот юзернейм уже занят. Попробуйте другой.")

        self.db.set("heroku.inline", "custom_bot", username)
        self.db.save()
        self._complete()


# -- HTTP layer ---------------------------------------------------------


def _json(payload: dict, status: int = 200) -> web.Response:
    return web.Response(
        text=json.dumps(payload, ensure_ascii=False),
        status=status,
        content_type="application/json",
        charset="utf-8",
    )


def build_app(wizard: WebLoginWizard, token: str) -> web.Application:
    @web.middleware
    async def guard(request: web.Request, handler):
        if request.path.startswith("/api/"):
            supplied = request.headers.get("X-Login-Token", "")
            if not secrets.compare_digest(supplied, token):
                return _json({"ok": False, "error": "forbidden"}, 403)
        else:
            supplied = request.query.get("t", "")
            if not secrets.compare_digest(supplied, token):
                return web.Response(
                    text="lafix: open the link printed in the terminal",
                    status=403,
                    content_type="text/plain",
                )
        response = await handler(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def index(_request):
        from .version import __version__

        return web.Response(
            text=PAGE.replace("__VERSION__", ".".join(map(str, __version__))).replace("__TOKEN__", token),
            content_type="text/html",
            charset="utf-8",
        )

    async def font(_request):
        return web.FileResponse(ASSETS_DIR / "manrope" / "README.woff2")

    async def logo(_request):
        try:
            data = (ASSETS_DIR / "logo.png").read_bytes()
        except OSError:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="image/png")

    async def state(_request):
        return _json({"ok": True, "state": wizard.state()})

    async def body(request) -> dict:
        try:
            data = await request.json()
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def action(run):
        async def handler(request):
            request_body = await body(request) if request.method == "POST" else {}
            try:
                await run(request_body)
            except LoginError as exc:
                return _json(
                    {"ok": False, "error": str(exc), "state": wizard.state()}, 400
                )
            except Exception as exc:
                logger.exception("Web login action failed")
                return _json(
                    {
                        "ok": False,
                        "error": f"Внутренняя ошибка: {type(exc).__name__}",
                        "state": wizard.state(),
                    },
                    500,
                )
            return _json({"ok": True, "state": wizard.state()})

        return handler

    app = web.Application(middlewares=[guard])
    app.router.add_get("/", index)
    app.router.add_get("/assets/manrope.woff2", font)
    app.router.add_get("/assets/logo.png", logo)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/edit-api", action(lambda _d: wizard.edit_api()))
    app.router.add_post(
        "/api/api", action(lambda d: wizard.submit_api(d.get("api_id"), d.get("api_hash")))
    )
    app.router.add_post("/api/phone", action(lambda d: wizard.submit_phone(d.get("phone"))))
    app.router.add_post("/api/resend", action(lambda _d: wizard.resend_code()))
    app.router.add_post("/api/code", action(lambda d: wizard.submit_code(d.get("code"))))
    app.router.add_post(
        "/api/password", action(lambda d: wizard.submit_password(d.get("password")))
    )
    app.router.add_post("/api/qr", action(lambda _d: wizard.start_qr()))
    app.router.add_post("/api/qr/cancel", action(lambda _d: wizard.cancel_qr()))
    app.router.add_post("/api/bot", action(lambda d: wizard.submit_bot(d.get("username"))))
    return app


async def start_server(wizard: WebLoginWizard):
    token = secrets.token_urlsafe(24)
    arguments = wizard.heroku.arguments
    host = (getattr(arguments, "web_host", None) or DEFAULT_HOST).strip() or DEFAULT_HOST
    try:
        port = int(getattr(arguments, "web_port", None) or DEFAULT_PORT)
    except (TypeError, ValueError):
        port = DEFAULT_PORT

    if host not in ("0.0.0.0", "::"):
        logger.info("Local login page is bound to %s", host)

    runner = web.AppRunner(build_app(wizard, token), access_log=None)
    await runner.setup()
    candidates = [port] if port == 0 else list(range(port, port + PORT_SCAN))
    last_error = None
    for candidate in candidates:
        site = web.TCPSite(runner, host, candidate)
        try:
            await site.start()
        except OSError as exc:
            last_error = exc
            continue
        bound = candidate
        if candidate == 0:
            sockets = getattr(getattr(site, "_server", None), "sockets", None) or []
            if sockets:
                bound = sockets[0].getsockname()[1]
        return runner, host, bound, token
    await runner.cleanup()
    raise RuntimeError(
        f"Unable to bind the web login page on {host}:{port}: {last_error}"
    )


async def run(heroku) -> bool:
    """Serve the local login page until the user finishes authorization."""
    wizard = WebLoginWizard(heroku)
    runner, host, port, token = await start_server(wizard)
    url = f"http://{_url_host(host)}:{port}/?t={token}"

    print()
    print("  lafix · вход через браузер")
    print(f"  Откройте ссылку: {url}")
    print()
    sys.stdout.flush()
    logger.info("Local login page: http://%s:%s/", _url_host(host), port)

    if _browser_allowed(host):
        asyncio.ensure_future(asyncio.to_thread(webbrowser.open, url))

    try:
        await wizard.done_event.wait()
    except asyncio.CancelledError:
        await wizard.close()
        raise
    finally:
        await runner.cleanup()

    wizard._stop_qr()
    client = wizard.client
    if wizard.step != "done" or client is None:
        await wizard.close()
        return False

    try:
        await heroku.save_client_session(client, restart=False)
    except Exception:
        logger.exception("Unable to save the authorized session")
        await wizard.close()
        return False

    heroku.clients += [client]
    return True


PAGE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>lafix — подключение юзербота</title>
<meta name="theme-color" content="#100e19">
<meta name="referrer" content="no-referrer">
<link rel="icon" href="/assets/logo.png?t=__TOKEN__">
<style>
@font-face{font-family:Manrope;src:url("/assets/manrope.woff2?t=__TOKEN__") format("woff2");font-weight:200 800;font-display:swap}
:root{
 color-scheme:dark;--page:#0d1117;--surface:#1f1f25;--ink:#e4e1e9;--muted:#c7c5d0;
 --accent:#c1c5ff;--mint:#9fdbcb;--line:#46464f;--edge:#73737e;--field:#16161c;
 --selected:#3c4279;--on-selected:#e0e0ff;--hover:#32323c;--primary:#bfc2ff;--on-primary:#252b60;
 --secondary:#444559;--tertiary:#5e3c53;--on-secondary:#e1e0f9;
 --error:#ffbdd0;--error-bg:#472c40;--success-bg:#233f3e;
 background:var(--page);color:var(--ink);font:500 16px/1.5 Manrope,system-ui,sans-serif
}
:root[data-theme="light"]{
 color-scheme:light;--page:#faf9fd;--surface:#efedf4;--ink:#1b1b21;--muted:#46464f;
 --accent:#444b92;--mint:#116c56;--line:#c7c5d0;--edge:#90909c;--field:#fcfaff;
 --selected:#e0e0ff;--on-selected:#3c4279;--hover:#e1dfea;--primary:#515799;--on-primary:#fff;
 --secondary:#e1e0f9;--tertiary:#ffd7ef;--on-secondary:#444559;
 --error:#922046;--error-bg:#ffe4ed;--success-bg:#def7ee
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;min-height:100vh;min-height:100svh;display:grid;place-items:center;padding:clamp(16px,4vw,60px)}
.card{width:min(920px,100%);display:grid;grid-template-columns:41% minmax(0,1fr);overflow:hidden;background:var(--surface);border-radius:28px;border:1px solid var(--line);box-shadow:0 16px 56px #01040914;min-width:0}
.top{display:flex;align-items:center;gap:14px;grid-column:1/-1;padding:20px 30px;border-bottom:1px solid var(--line)}

.brand{font-size:34px;line-height:1;font-weight:700;letter-spacing:-.5px}
.badges{display:flex;gap:8px;margin-left:auto}
.badges a{display:flex;gap:6px;padding:0 12px;border-radius:12px;background:var(--secondary);color:var(--on-secondary);text-decoration:none;font:600 14px/32px Manrope,system-ui}
.badges a:first-child{background:var(--selected);color:var(--on-selected)}
.badges a:hover{text-decoration:underline}
.theme{width:38px;height:38px;display:grid;place-items:center;border:1px solid var(--edge);border-radius:50%;background:transparent;color:inherit}
.theme:hover{background:var(--hover)}
.theme svg{width:19px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round}
.moon,[data-theme="light"] .sun{display:none}
[data-theme="light"] .moon{display:block}
.cover{position:relative;overflow:hidden;display:flex;flex-direction:column;justify-content:center;padding:16px 0 26px;border-right:1px solid var(--line);background:var(--surface)}
.art{position:relative;display:grid;place-items:center;width:100%;aspect-ratio:1.18;margin:auto 0}
.art img{width:55%;border-radius:50%;box-shadow:0 0 0 7px var(--surface),0 0 0 8px var(--line)}
.art svg{position:absolute;overflow:visible}
.stamp{width:48%;right:-10%;top:-14%;color:var(--selected)}
.flower{width:23%;left:5%;bottom:4%;color:var(--tertiary)}
.gear{width:12%;right:10%;bottom:10%;color:var(--secondary)}
.release{position:absolute;top:10%;right:6%;font-size:14px;font-weight:600;color:var(--on-selected);background:var(--selected);border-radius:12px;padding:5px 12px}

.cover p{margin:0;text-align:center;font-size:20px;font-weight:700;letter-spacing:-.5px}
.cover small{display:block;color:var(--muted);margin-top:4px;text-align:center;font-size:14px}
.content{display:flex;flex-direction:column;justify-content:center;min-width:0;padding:32px clamp(26px,4.3vw,56px)}
.steps{display:flex;list-style:none;margin:0 0 32px;padding:0;gap:7px}
.steps li{flex:1;min-width:0;font-size:12px;color:var(--muted);font-weight:700}
.steps li:before{content:"";display:block;margin-bottom:8px;height:5px;background:var(--line);border-radius:12px}
.steps .active{color:var(--accent)}
.steps .done{color:var(--mint)}
.steps .active:before,.steps .done:before{background:currentColor}
h2{font-size:clamp(24px,3vw,31px);line-height:1.2;letter-spacing:-.3px;margin:0 0 20px;font-weight:700}
.lead{margin:0 0 19px;font-size:14px;color:var(--muted);line-height:1.55;overflow-wrap:anywhere}
.lead a{color:var(--accent);font-weight:700}
.tabs{display:flex;background:var(--field);padding:5px;border-radius:14px;margin-bottom:22px}
button,input{font:inherit}
button{border:0;cursor:pointer;font-weight:700;transition:background-color .16s}
button:focus-visible,a:focus-visible{outline:3px solid var(--mint);outline-offset:3px}
.tab{display:flex;align-items:center;justify-content:center;gap:8px;flex:1;font-size:14px;min-height:44px;border-radius:10px;background:transparent;color:var(--muted)}
.tab.active{color:var(--on-selected);background:var(--selected)}
.tab svg,footer svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;flex:none}
label{display:block;margin-bottom:18px;color:var(--ink);font-size:14px;font-weight:600}
input{display:block;width:100%;margin-top:7px;padding:14px 17px;min-height:54px;font-size:16px;font-weight:500;background:var(--field);border:1px solid var(--edge);border-radius:12px;outline:none;color:var(--ink)}
input:focus{border-color:var(--accent);box-shadow:0 0 0 2px #d2b6ff33}
input::placeholder{color:var(--muted)}
.btn{display:flex;justify-content:center;align-items:center;gap:12px;width:100%;min-height:54px;border-radius:12px;padding:12px;font-size:15px}
.primary{background:var(--primary);color:var(--on-primary)}
.primary:after{content:"";width:19px;height:16px;background:currentColor;clip-path:polygon(0 44%,80% 44%,50% 9%,58% 0,100% 50%,58% 100%,50% 91%,80% 56%,0 56%)}
.primary:hover{filter:brightness(1.07)}
.ghost{margin-top:8px;color:var(--accent);background:transparent}
.ghost:hover,.tab:not(.active):hover{background:var(--hover)}
button:disabled{opacity:.6;cursor:wait}
.err,#offline{display:none;color:var(--error);background:var(--error-bg);border-radius:14px;padding:12px 14px;margin:0 0 15px;font-size:14px;overflow-wrap:anywhere}
.err.show,#offline.show{display:block}
.err.ok{background:var(--success-bg);color:var(--mint)}
.small,#loading{color:var(--muted);font-size:13px}
.qr-wrap{max-width:100%;width:236px;margin:auto;padding:12px;background:white;border-radius:20px}
#qr-img{display:block;width:100%;aspect-ratio:1;image-rendering:pixelated}
#pane-qr .small,.step.done{text-align:center}
.check{display:grid;place-items:center;margin:0 auto 20px;background:var(--success-bg);color:var(--mint);font-size:42px;width:80px;height:80px;border-radius:50%}
footer{display:flex;align-items:center;justify-content:center;gap:8px;margin-top:28px;color:var(--muted);font-size:12px}
footer svg{color:var(--mint);width:16px}
@media(max-width:760px){
 body{padding:14px}
 .card{max-width:500px;grid-template-columns:100%;border-radius:24px}
 .top{padding:16px 20px;gap:10px}
 .theme{margin-left:auto}
 .badges{display:none}
 .brand{font-size:29px}
 .cover{padding:0 20px;min-height:112px;border-right:0;border-bottom:1px solid var(--line)}
 .cover p{font-size:16px;text-align:left;max-width:58%}.cover small{display:none}
 .art{position:absolute;right:0;width:42%;max-width:152px}
 .release{display:none}.stamp{top:-4%}.flower{bottom:11%}.gear{bottom:17%}
 .content{padding:24px 20px 18px}
 .steps{margin-bottom:24px}.steps li{font-size:11px}
 footer{margin-top:22px}
}
@media(max-width:370px){
 body{padding:6px}.content{padding-inline:10px}.tab{font-size:13px;gap:4px}
 .cover{padding:0 14px}.cover p{font-size:13px}.steps li{font-size:10px}
}
@media (prefers-reduced-motion:no-preference){
 .card{animation:arrive .56s cubic-bezier(.2,.8,.2,1) both}
 .art svg{animation:spin 42s linear infinite}
 .art .flower{animation:spin 26s linear reverse infinite}
 .art .gear{animation-duration:19s}
 .art img{animation:float 6s ease-in-out infinite}
 .step,#pane-phone,#pane-qr,.err.show{animation:reveal .35s ease-out both}
 .steps li:before{transition:background-color .4s}
 .tabs{position:relative;isolation:isolate}
 .tabs:before{content:"";position:absolute;inset:5px auto 5px 5px;width:calc(50% - 5px);background:var(--selected);border-radius:10px;z-index:-1;transition:transform .32s cubic-bezier(.22,.85,.32,1)}
 .tabs:has([data-tab=qr].active):before{transform:translateX(100%)}
 .tabs .tab.active{background:transparent}
 .primary{transition:transform .2s,filter .2s}
 .primary:after{transition:transform .22s}
 .primary:hover:not(:disabled):after{transform:translateX(5px)}
 .primary:active:not(:disabled){transform:scale(.98)}
 .check{animation:pop .5s cubic-bezier(.18,1.5,.4,1) both}
 @keyframes arrive{from{opacity:0;transform:translateY(14px)}}
 @keyframes reveal{from{opacity:0;transform:translateY(7px)}}
 @keyframes spin{to{transform:rotate(360deg)}}
 @keyframes float{50%{transform:translateY(-4px)}}
 @keyframes pop{from{opacity:0;transform:scale(.6)}}
}
@supports not selector(:has(*)){
 .tabs:before{display:none}
 .tabs .tab.active{background:var(--selected)}
}
</style>
</head>
<body>
<main class="card">
  <header class="top">
    <div class="brand">lafix</div>
    <nav class="badges" aria-label="lafix">
      <a href="https://t.me/lafixub" target="_blank" rel="noreferrer"><span>Channel</span><span>@lafixub</span></a>
      <a href="https://t.me/zewilar" target="_blank" rel="noreferrer"><span>Owner</span><span>@zewilar</span></a>
    </nav>
    <button class="theme" type="button" aria-label="Включить светлую тему">
      <svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M19 5l-1.5 1.5m-11 11L5 19"/></svg>
      <svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.7 14A9 9 0 0 1 10 3.3 9 9 0 1 0 20.7 14Z"/></svg>
    </button>
  </header>
  <aside class="cover">
    <div class="art" aria-hidden="true">
      <svg class="stamp" viewBox="0 0 100 100"><path fill="currentColor" d="M50.0,0.0 51.7,0.3 53.4,1.3 54.9,2.9 56.3,4.9 57.5,7.3 58.6,9.7 59.4,12.2 60.2,14.4 61.0,16.2 61.8,17.6 62.7,18.5 63.9,18.8 65.3,18.6 67.0,18.0 69.0,17.1 71.2,16.0 73.6,14.9 76.1,14.0 78.6,13.4 80.9,13.1 83.0,13.4 84.7,14.1 85.9,15.3 86.6,17.0 86.9,19.1 86.6,21.4 86.0,23.9 85.1,26.4 84.0,28.8 82.9,31.0 82.0,33.0 81.4,34.7 81.2,36.1 81.5,37.3 82.4,38.2 83.8,39.0 85.6,39.8 87.8,40.6 90.3,41.4 92.7,42.5 95.1,43.7 97.1,45.1 98.7,46.6 99.7,48.3 100.0,50.0 99.7,51.7 98.7,53.4 97.1,54.9 95.1,56.3 92.7,57.5 90.3,58.6 87.8,59.4 85.6,60.2 83.8,61.0 82.4,61.8 81.5,62.7 81.2,63.9 81.4,65.3 82.0,67.0 82.9,69.0 84.0,71.2 85.1,73.6 86.0,76.1 86.6,78.6 86.9,80.9 86.6,83.0 85.9,84.7 84.7,85.9 83.0,86.6 80.9,86.9 78.6,86.6 76.1,86.0 73.6,85.1 71.2,84.0 69.0,82.9 67.0,82.0 65.3,81.4 63.9,81.2 62.7,81.5 61.8,82.4 61.0,83.8 60.2,85.6 59.4,87.8 58.6,90.3 57.5,92.7 56.3,95.1 54.9,97.1 53.4,98.7 51.7,99.7 50.0,100.0 48.3,99.7 46.6,98.7 45.1,97.1 43.7,95.1 42.5,92.7 41.4,90.3 40.6,87.8 39.8,85.6 39.0,83.8 38.2,82.4 37.3,81.5 36.1,81.2 34.7,81.4 33.0,82.0 31.0,82.9 28.8,84.0 26.4,85.1 23.9,86.0 21.4,86.6 19.1,86.9 17.0,86.6 15.3,85.9 14.1,84.7 13.4,83.0 13.1,80.9 13.4,78.6 14.0,76.1 14.9,73.6 16.0,71.2 17.1,69.0 18.0,67.0 18.6,65.3 18.8,63.9 18.5,62.7 17.6,61.8 16.2,61.0 14.4,60.2 12.2,59.4 9.7,58.6 7.3,57.5 4.9,56.3 2.9,54.9 1.3,53.4 0.3,51.7 0.0,50.0 0.3,48.3 1.3,46.6 2.9,45.1 4.9,43.7 7.3,42.5 9.7,41.4 12.2,40.6 14.4,39.8 16.2,39.0 17.6,38.2 18.5,37.3 18.8,36.1 18.6,34.7 18.0,33.0 17.1,31.0 16.0,28.8 14.9,26.4 14.0,23.9 13.4,21.4 13.1,19.1 13.4,17.0 14.1,15.3 15.3,14.1 17.0,13.4 19.1,13.1 21.4,13.4 23.9,14.0 26.4,14.9 28.8,16.0 31.0,17.1 33.0,18.0 34.7,18.6 36.1,18.8 37.3,18.5 38.2,17.6 39.0,16.2 39.8,14.4 40.6,12.2 41.4,9.7 42.5,7.3 43.7,4.9 45.1,2.9 46.6,1.3 48.3,0.3Z"/></svg>
      <svg class="gear" viewBox="0 0 100 100"><path fill="currentColor" d="M50.0,0.0 51.8,0.1 53.5,0.4 55.1,1.2 56.8,2.1 58.2,3.5 59.0,7.8 60.1,9.4 61.3,10.6 62.5,11.5 63.7,12.4 65.0,12.9 66.3,13.4 67.6,13.8 69.1,14.1 70.7,14.1 72.5,14.1 75.7,11.8 78.2,11.2 80.0,11.5 81.8,12.2 83.4,12.9 84.7,14.1 85.9,15.3 87.1,16.6 87.8,18.2 88.5,20.0 88.8,21.8 88.2,24.3 85.9,27.5 85.9,29.3 85.9,30.9 86.2,32.4 86.6,33.7 87.1,35.0 87.6,36.3 88.5,37.5 89.4,38.7 90.6,39.9 92.2,41.0 96.5,41.8 97.9,43.2 98.8,44.9 99.6,46.5 99.9,48.2 100.0,50.0 99.9,51.8 99.6,53.5 98.8,55.1 97.9,56.8 96.5,58.2 92.2,59.0 90.6,60.1 89.4,61.3 88.5,62.5 87.6,63.7 87.1,65.0 86.6,66.3 86.2,67.6 85.9,69.1 85.9,70.7 85.9,72.5 88.2,75.7 88.8,78.2 88.5,80.0 87.8,81.8 87.1,83.4 85.9,84.7 84.7,85.9 83.4,87.1 81.8,87.8 80.0,88.5 78.2,88.8 75.7,88.2 72.5,85.9 70.7,85.9 69.1,85.9 67.6,86.2 66.3,86.6 65.0,87.1 63.7,87.6 62.5,88.5 61.3,89.4 60.1,90.6 59.0,92.2 58.2,96.5 56.8,97.9 55.1,98.8 53.5,99.6 51.8,99.9 50.0,100.0 48.2,99.9 46.5,99.6 44.9,98.8 43.2,97.9 41.8,96.5 41.0,92.2 39.9,90.6 38.7,89.4 37.5,88.5 36.3,87.6 35.0,87.1 33.7,86.6 32.4,86.2 30.9,85.9 29.3,85.9 27.5,85.9 24.3,88.2 21.8,88.8 20.0,88.5 18.2,87.8 16.6,87.1 15.3,85.9 14.1,84.7 12.9,83.4 12.2,81.8 11.5,80.0 11.2,78.2 11.8,75.7 14.1,72.5 14.1,70.7 14.1,69.1 13.8,67.6 13.4,66.3 12.9,65.0 12.4,63.7 11.5,62.5 10.6,61.3 9.4,60.1 7.8,59.0 3.5,58.2 2.1,56.8 1.2,55.1 0.4,53.5 0.1,51.8 0.0,50.0 0.1,48.2 0.4,46.5 1.2,44.9 2.1,43.2 3.5,41.8 7.8,41.0 9.4,39.9 10.6,38.7 11.5,37.5 12.4,36.3 12.9,35.0 13.4,33.7 13.8,32.4 14.1,30.9 14.1,29.3 14.1,27.5 11.8,24.3 11.2,21.8 11.5,20.0 12.2,18.2 12.9,16.6 14.1,15.3 15.3,14.1 16.6,12.9 18.2,12.2 20.0,11.5 21.8,11.2 24.3,11.8 27.5,14.1 29.3,14.1 30.9,14.1 32.4,13.8 33.7,13.4 35.0,12.9 36.3,12.4 37.5,11.5 38.7,10.6 39.9,9.4 41.0,7.8 41.8,3.5 43.2,2.1 44.9,1.2 46.5,0.4 48.2,0.1Z"/></svg>
      <svg class="flower" viewBox="0 0 100 100"><path fill="currentColor" d="M50.0,0.0 51.8,0.2 53.5,0.5 55.2,1.1 56.8,2.0 58.3,3.1 59.7,4.4 61.0,5.7 62.3,7.3 63.3,9.0 64.3,10.8 65.1,12.6 65.8,14.4 66.5,16.2 67.0,18.0 67.5,19.7 67.9,21.3 68.3,22.8 68.8,24.2 69.2,25.4 69.7,26.5 70.2,27.6 70.9,28.4 71.6,29.1 72.4,29.8 73.5,30.3 74.6,30.8 75.8,31.2 77.2,31.7 78.7,32.1 80.3,32.5 82.0,33.0 83.8,33.5 85.6,34.2 87.4,34.9 89.2,35.7 91.0,36.7 92.7,37.7 94.3,39.0 95.6,40.3 96.9,41.7 98.0,43.2 98.9,44.8 99.5,46.5 99.8,48.2 100.0,50.0 99.8,51.8 99.5,53.5 98.9,55.2 98.0,56.8 96.9,58.3 95.6,59.7 94.3,61.0 92.7,62.3 91.0,63.3 89.2,64.3 87.4,65.1 85.6,65.8 83.8,66.5 82.0,67.0 80.3,67.5 78.7,67.9 77.2,68.3 75.8,68.8 74.6,69.2 73.5,69.7 72.4,70.2 71.6,70.9 70.9,71.6 70.2,72.4 69.7,73.5 69.2,74.6 68.8,75.8 68.3,77.2 67.9,78.7 67.5,80.3 67.0,82.0 66.5,83.8 65.8,85.6 65.1,87.4 64.3,89.2 63.3,91.0 62.3,92.7 61.0,94.3 59.7,95.6 58.3,96.9 56.8,98.0 55.2,98.9 53.5,99.5 51.8,99.8 50.0,100.0 48.2,99.8 46.5,99.5 44.8,98.9 43.2,98.0 41.7,96.9 40.3,95.6 39.0,94.3 37.7,92.7 36.7,91.0 35.7,89.2 34.9,87.4 34.2,85.6 33.5,83.8 33.0,82.0 32.5,80.3 32.1,78.7 31.7,77.2 31.2,75.8 30.8,74.6 30.3,73.5 29.8,72.4 29.1,71.6 28.4,70.9 27.6,70.2 26.5,69.7 25.4,69.2 24.2,68.8 22.8,68.3 21.3,67.9 19.7,67.5 18.0,67.0 16.2,66.5 14.4,65.8 12.6,65.1 10.8,64.3 9.0,63.3 7.3,62.3 5.7,61.0 4.4,59.7 3.1,58.3 2.0,56.8 1.1,55.2 0.5,53.5 0.2,51.8 0.0,50.0 0.2,48.2 0.5,46.5 1.1,44.8 2.0,43.2 3.1,41.7 4.4,40.3 5.7,39.0 7.3,37.7 9.0,36.7 10.8,35.7 12.6,34.9 14.4,34.2 16.2,33.5 18.0,33.0 19.7,32.5 21.3,32.1 22.8,31.7 24.2,31.2 25.4,30.8 26.5,30.3 27.6,29.8 28.4,29.1 29.1,28.4 29.8,27.6 30.3,26.5 30.8,25.4 31.2,24.2 31.7,22.8 32.1,21.3 32.5,19.7 33.0,18.0 33.5,16.2 34.2,14.4 34.9,12.6 35.7,10.8 36.7,9.0 37.7,7.3 39.0,5.7 40.3,4.4 41.7,3.1 43.2,2.0 44.8,1.1 46.5,0.5 48.2,0.2Z"/></svg>
      <img src="/assets/logo.png?t=__TOKEN__" alt="">
      <span class="release">v__VERSION__</span>
    </div>
    <div><p>Подключение юзербота</p><small>Настройка на этом устройстве</small></div>
  </aside>
  <div class="content">
  <ol class="steps" aria-label="Этапы подключения">
    <li>API</li><li>Telegram</li><li>Бот</li><li>Готово</li>
  </ol>
  <div id="loading" role="status">Загружаем настройки…</div>
  <div id="offline" role="alert">Нет связи с lafix. Проверьте терминал. Повторяем подключение…</div>
  <section class="step" id="step-api" hidden>
    <h2>Данные приложения</h2>
    <p class="lead">Укажите <b>API ID</b> и <b>API hash</b> — их выдаёт Telegram на
      <a href="https://my.telegram.org/apps" target="_blank" rel="noreferrer">my.telegram.org/apps</a>.</p>
    <form id="form-api" autocomplete="off">
      <label>API ID<input id="api-id" inputmode="numeric" placeholder="1234567" required></label>
      <label>API hash<input id="api-hash" type="password" placeholder="32 символа" maxlength="32" spellcheck="false" required></label>
      <div class="err" data-err role="status"></div>
      <button class="btn primary" type="submit">Продолжить</button>
    </form>
  </section>

  <section class="step" id="step-login" hidden>
    <h2>Вход в Telegram</h2>
    <div class="tabs">
      <button class="tab active" data-tab="phone" type="button" aria-controls="pane-phone"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 18h4"/></svg>По номеру</button>
      <button class="tab" data-tab="qr" type="button" aria-controls="pane-qr"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 13v4h4v4m3-8v4m-8 4h2m5 0h2"/></svg>QR-код</button>
    </div>
    <div class="err" id="login-error" data-err role="alert"></div>
    <div id="pane-phone">
      <p class="lead">Укажите номер телефона в международном формате.</p>
      <form id="form-phone">
        <label>Номер телефона<input id="phone" type="tel" autocomplete="tel" inputmode="tel" placeholder="+7 999 123-45-67" required></label>
        <div class="err" data-err role="status"></div>
        <button class="btn primary" type="submit">Получить код</button>
      </form>
    </div>
    <div id="pane-qr" hidden>
      <p class="lead">Откройте Telegram → <b>Настройки → Устройства → Подключить устройство</b>
        и отсканируйте код.</p>
      <div class="qr-wrap"><img id="qr-img" alt="QR-код для входа"></div>
      <p class="muted small">Код обновляется сам. Не успели — просто отсканируйте новый.</p>
    </div>
  </section>

  <section class="step" id="step-code" hidden>
    <h2>Код подтверждения</h2>
    <p class="lead">Telegram отправил код на номер <b id="code-phone"></b>. Введите его ниже.</p>
    <form id="form-code">
      <label>Код из Telegram<input id="code" inputmode="numeric" autocomplete="one-time-code" placeholder="12345" maxlength="6" required></label>
      <div class="err" data-err role="status"></div>
      <button class="btn primary" type="submit">Подтвердить</button>
    </form>
    <button class="btn ghost" id="btn-resend" type="button">Отправить код ещё раз</button>
  </section>

  <section class="step" id="step-password" hidden>
    <h2>Облачный пароль</h2>
    <p class="lead">На аккаунте включена двухэтапная аутентификация. Введите облачный пароль.</p>
    <p class="muted small" id="pwd-hint" hidden></p>
    <form id="form-password">
      <label>Пароль<input id="password" type="password" autocomplete="current-password" required></label>
      <div class="err" data-err role="status"></div>
      <button class="btn primary" type="submit">Войти</button>
    </form>
  </section>

  <section class="step" id="step-bot" hidden>
    <h2>Инлайн-бот</h2>
    <p class="lead">Укажите юзернейм инлайн-бота для lafix. Если бота ещё нет — создайте его в
      <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">@BotFather</a> командой <code>/newbot</code>.</p>
    <form id="form-bot" autocomplete="off">
      <label>Юзернейм бота<input id="bot" placeholder="@my_lafix_bot" spellcheck="false" required></label>
      <div class="err" data-err role="status"></div>
      <button class="btn primary" type="submit">Сохранить и продолжить</button>
    </form>
  </section>

  <section class="step done" id="step-done" hidden>
    <div class="check">✓</div>
    <h2>Аккаунт подключён</h2>
    <p class="lead" id="done-text">Сессия сохранена. lafix запускается — эту страницу можно закрыть.</p>
  </section>

  <button class="btn ghost" id="edit-api" type="button" hidden>← Изменить API ID и API hash</button>
  <footer><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/></svg>Локальное подключение</footer>
  </div>
</main>

<script>
(function () {
  "use strict";
  var themeButton = document.querySelector(".theme");
  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    themeButton.title = theme === "light" ? "Включить тёмную тему" : "Включить светлую тему";
    themeButton.setAttribute("aria-label", themeButton.title);
    document.querySelector('meta[name="theme-color"]').content = theme === "light" ? "#faf9fd" : "#0d1117";
  }
  var theme = "dark";
  try { if (localStorage.getItem("lafix.theme") === "light") theme = "light"; } catch (_) {}
  setTheme(theme);
  themeButton.addEventListener("click", function () {
    theme = theme === "dark" ? "light" : "dark";
    setTheme(theme);
    try { localStorage.setItem("lafix.theme", theme); } catch (_) {}
  });
  var TOKEN = "__TOKEN__";
  var SECTIONS = {
    api: "step-api",
    phone: "step-login",
    qr: "step-login",
    code: "step-code",
    password: "step-password",
    bot: "step-bot",
    done: "step-done"
  };
  var lastStep = null;
  var lastError = "";
  var pollTimer = null;
  var pending = false;
  var revision = 0;

  function $(sel) { return document.querySelector(sel); }
  function $all(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }

  async function call(path, payload, method) {
    var opts = {
      method: method || "POST",
      headers: { "X-Login-Token": TOKEN },
      cache: "no-store"
    };
    if (opts.method === "POST") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(payload || {});
    }
    var res = await fetch(path, opts);
    var data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || !data || data.ok === false) {
      var err = new Error((data && data.error) || ("HTTP " + res.status));
      err.state = data && data.state ? data.state : null;
      throw err;
    }
    return data.state;
  }

  function note(form, text, ok) {
    var box = form.id === "form-phone" ? $("#login-error") : form.querySelector("[data-err]");
    if (!box) return;
    box.textContent = text || "";
    box.classList.toggle("show", !!text);
    box.classList.toggle("ok", !!ok);
  }

  function clearNotes() {
    $all("[data-err]").forEach(function (box) {
      box.textContent = "";
      box.classList.remove("show", "ok");
    });
  }

  function applyState(s) {
    if (!s) return;
    $("#loading").hidden = true;
    $("#offline").classList.remove("show");
    if (s.step !== lastStep) {
      clearNotes();
      lastStep = s.step;
      lastError = "";
    }
    var current = SECTIONS[s.step] || "step-api";
    $("#edit-api").hidden = !["phone", "qr", "code", "password"].includes(s.step);
    if (s.step === "api") {
      if (!$("#api-id").value && s.api_id) $("#api-id").value = s.api_id;
      $("#code").value = $("#password").value = "";
    } else {
      $("#api-hash").value = "";
    }
    $all(".step").forEach(function (el) { el.hidden = el.id !== current; });

    var index = s.step === "api" ? 0 : s.step === "bot" ? 2 : s.step === "done" ? 3 : 1;
    $all(".steps li").forEach(function (li, i) {
      li.classList.toggle("done", i < index);
      li.classList.toggle("active", i === index);
      if (i === index) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    });

    var onQr = s.step === "qr";
    $all(".tab").forEach(function (t) {
      var selected = (t.dataset.tab === "qr") === onQr;
      t.classList.toggle("active", selected);
      t.setAttribute("aria-pressed", String(selected));
    });
    $("#pane-phone").hidden = onQr;
    $("#pane-qr").hidden = !onQr;

    if (s.step === "phone") {
      var phone = $("#phone");
      if (phone && !phone.value && s.phone) phone.value = s.phone;
    }
    if (onQr && s.qr) {
      var qr = $("#qr-img");
      if (qr.dataset.v !== s.qr) { qr.src = s.qr; qr.dataset.v = s.qr; }
    }
    if (s.step === "code") {
      $("#code-phone").textContent = s.phone || "";
      var codeInput = $("#code");
      if (codeInput && !codeInput.value) codeInput.focus();
    }
    if (s.step === "password") {
      var hint = $("#pwd-hint");
      hint.hidden = !s.password_hint;
      hint.textContent = s.password_hint ? ("Подсказка: " + s.password_hint) : "";
      var pwd = $("#password");
      if (pwd && !pwd.value) pwd.focus();
    }
    if (s.step === "bot") {
      var bot = $("#bot");
      if (bot && !bot.value && s.bot_suggestion) bot.placeholder = "@" + s.bot_suggestion;
    }
    if (s.step === "done") {
      stopPolling();
      var who = s.user && (s.user.name || s.user.username);
      if (who) {
        $("#done-text").textContent = "Аккаунт " + who + " подключён. lafix запускается — эту страницу можно закрыть.";
      }
    }
    if (s.error && s.error !== lastError) {
      lastError = s.error;
      var form = document.querySelector("#" + current + " form");
      if (form) note(form, s.error, false);
    }
  }

  function pollError(message, s) {
    var form = document.querySelector("#" + (SECTIONS[s.step] || "step-api") + " form");
    if (form) note(form, message, false);
  }

  function stopPolling() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  function setBusy(busy) {
    pending = busy;
    revision++;
    $all(".content button").forEach(function (b) { b.disabled = busy; });
  }

  function startPolling() {
    if (pollTimer || lastStep === "done") return;
    var checking = false;
    var failures = 0;
    pollTimer = setInterval(async function () {
      if (pending || checking) return;
      checking = true;
      var epoch = revision;
      try {
        var s = await call("/api/state", null, "GET");
        if (!s || epoch !== revision) return;
        failures = 0;
        $("#offline").classList.remove("show");
        if (s.step !== lastStep) applyState(s);
        else {
          if (s.step === "qr" && s.qr) {
            var qr = $("#qr-img");
            if (qr.dataset.v !== s.qr) { qr.src = s.qr; qr.dataset.v = s.qr; }
          }
          if (s.error && s.error !== lastError) { lastError = s.error; pollError(s.error, s); }
        }
      } catch (e) {
        if (epoch === revision && ++failures >= 2) $("#offline").classList.add("show");
      } finally { checking = false; }
    }, 1200);
  }

  function bindForm(id, path, collect) {
    var form = document.getElementById(id);
    form.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      note(form, "", false);
      if (pending) return;
      setBusy(true);
      try {
        var s = await call(path, collect());
        applyState(s);
      } catch (err) {
        note(form, err.message || "Что-то пошло не так", false);
        if (err.state) applyState(err.state);
      } finally {
        setBusy(false);
      }
    });
  }

  $("#edit-api").addEventListener("click", async function () {
    if (pending) return;
    setBusy(true);
    try {
      applyState(await call("/api/edit-api", {}));
      $("#api-id").focus();
    } catch (err) {
      if (err.state) applyState(err.state);
      var form = $(".step:not([hidden]) form");
      if (form) note(form, err.message, false);
    } finally { setBusy(false); }
  });

  bindForm("form-api", "/api/api", function () {
    return { api_id: $("#api-id").value, api_hash: $("#api-hash").value };
  });
  bindForm("form-phone", "/api/phone", function () {
    return { phone: $("#phone").value };
  });
  bindForm("form-code", "/api/code", function () {
    return { code: $("#code").value };
  });
  bindForm("form-password", "/api/password", function () {
    return { password: $("#password").value };
  });
  bindForm("form-bot", "/api/bot", function () {
    return { username: $("#bot").value };
  });

  $("#btn-resend").addEventListener("click", async function () {
    if (pending) return;
    setBusy(true);
    var form = document.getElementById("form-code");
    note(form, "", false);
    try {
      var s = await call("/api/resend", {});
      applyState(s);
      note(form, "Код отправлен ещё раз", true);
    } catch (err) {
      note(form, err.message || "Не удалось отправить код", false);
      if (err.state) applyState(err.state);
    } finally { setBusy(false); }
  });

  $all(".tab").forEach(function (tab) {
    tab.addEventListener("click", async function () {
      var target = tab.dataset.tab;
      var current = lastStep === "qr" ? "qr" : "phone";
      if (pending || target === current) return;
      setBusy(true);
      var form = document.getElementById("form-phone");
      note(form, "", false);
      try {
        var s = await call(target === "qr" ? "/api/qr" : "/api/qr/cancel", {});
        applyState(s);
      } catch (err) {
        note(form, err.message || "Не удалось переключить способ входа", false);
        if (err.state) applyState(err.state);
      } finally { setBusy(false); }
    });
  });

  (async function init() {
    try {
      var s = await call("/api/state", null, "GET");
      if (s) applyState(s);
    } catch (e) {
      $("#loading").hidden = true;
      $("#offline").classList.add("show");
    }
    startPolling();
  })();
})();
</script>
</body>
</html>
"""
