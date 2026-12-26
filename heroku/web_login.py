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
QR_POLL_TIMEOUT = 8
DONE_DELAY = 0.5
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BROWSER_DISABLE_ENV = "LAFIX_NO_BROWSER"


class LoginError(Exception):
    """User-facing login failure shown on the page."""


def qr_svg(url: str) -> str:
    """Return the QR code for ``url`` as an SVG data URI."""
    code = QRCode(border=2)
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

        main_module.save_config_key("api_id", api_id)
        main_module.save_config_key("api_hash", api_hash)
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
        client = await self._ensure_client()

        try:
            await client.send_code_request(phone)
        except PhoneNumberInvalidError:
            raise LoginError(
                "Telegram не принял этот номер. Проверьте формат и код страны."
            )
        except PhoneNumberBannedError:
            raise LoginError("Этот номер заблокирован в Telegram.")
        except ApiIdInvalidError:
            raise LoginError(
                "Telegram отклонил API ID / API hash. Проверьте данные на my.telegram.org."
            )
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
        client = await self._ensure_client()
        try:
            qr_login = await client.qr_login()
        except FloodWaitError as exc:
            raise LoginError(
                f"Слишком много попыток. Попробуйте через {exc.seconds} сек."
            )
        except Exception as exc:
            logger.warning("Unable to start QR login: %s", exc)
            raise LoginError("Не удалось получить QR-код. Попробуйте ещё раз.")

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
                    await qr_login.wait(QR_POLL_TIMEOUT)
                except asyncio.TimeoutError:
                    if self.qr_login_obj is not qr_login or self.step != "qr":
                        return
                    await qr_login.recreate()
                    if self.qr_login_obj is qr_login:
                        self.qr_image = qr_svg(qr_login.url)
                    continue

                if self.qr_login_obj is not qr_login:
                    return
                self.qr_image = None
                self.qr_login_obj = None
                await self._after_login()
                return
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
        return web.Response(
            text=PAGE.replace("__TOKEN__", token),
            content_type="text/html",
            charset="utf-8",
        )

    async def font(_request):
        return web.FileResponse(ASSETS_DIR / "manrope" / "Manrope.ttf")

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
    app.router.add_get("/assets/manrope.ttf", font)
    app.router.add_get("/assets/logo.png", logo)
    app.router.add_get("/api/state", state)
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
@font-face{font-family:Manrope;src:url("/assets/manrope.ttf?t=__TOKEN__") format("truetype");font-weight:200 800;font-display:swap}
:root{
 color-scheme:dark;--page:#0d1117;--surface:#161b22;--cover:#211d30;--ink:#f0f3f6;--heading:#f3edff;
 --muted:#abb6c5;--accent:#b9bcff;--mint:#7ee2be;--line:#30363d;--edge:#495462;
 --selected:#3c4279;--hover:#242c38;--primary:#5862c4;--primary-hover:#626cd1;--dot:#b9bcff22;
 --error:#ffbdd0;--error-bg:#472c40;--success-bg:#233f3e;
 background:var(--page);color:var(--ink);font:500 16px/1.5 Manrope,system-ui,sans-serif
}
:root[data-theme="light"]{
 color-scheme:light;--page:#f6f8fa;--surface:#fff;--cover:#f0eaff;--heading:#302346;--ink:#1f2328;
 --muted:#525e6d;--accent:#494fa7;--mint:#116c56;--line:#d1d9e0;--edge:#a4afbf;
 --hover:#e8edf5;--dot:#6553ab22;--error:#922046;--error-bg:#ffe4ed;--success-bg:#def7ee
}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;min-height:100vh;min-height:100svh;display:grid;place-items:center;padding:clamp(16px,4vw,60px)}
.card{width:min(920px,100%);display:grid;grid-template-columns:41% minmax(0,1fr);overflow:hidden;background:var(--surface);border-radius:28px;border:1px solid var(--line);box-shadow:0 16px 56px #01040914;min-width:0}
.top{display:flex;align-items:center;gap:14px;grid-column:1/-1;background:var(--cover);color:var(--heading);padding:20px 30px;border-bottom:1px solid var(--line)}
.logo{width:52px;height:52px;border-radius:50%}
.brand{font-size:34px;line-height:1;font-weight:800;letter-spacing:-1.5px}
.badges{display:flex;gap:8px;margin-left:auto}
.badges a{display:flex;border-radius:6px;background:#545a92;color:white;overflow:hidden;text-decoration:none;font:600 12px/26px Manrope,system-ui}
.badges a:first-child{background:#5862c4}
.badges span{padding:0 9px}
.badges span:first-child{background:#3c4279}
.badges a:hover{filter:brightness(1.12)}
.theme{width:38px;height:38px;display:grid;place-items:center;border:1px solid var(--edge);border-radius:50%;background:transparent;color:inherit}
.theme:hover{background:var(--hover)}
.theme svg{width:19px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round}
.moon,[data-theme="light"] .sun{display:none}
[data-theme="light"] .moon{display:block}
.cover{position:relative;overflow:hidden;display:flex;flex-direction:column;justify-content:center;padding:16px 0 26px;border-right:1px solid var(--line);background:radial-gradient(var(--dot) 1px,transparent 1.2px) 0 0/18px 18px,var(--page)}
.art{display:block;width:100%;margin:auto 0}
.cover p{margin:0;text-align:center;font-size:20px;font-weight:750;letter-spacing:-.5px}
.cover small{display:block;color:var(--muted);margin-top:4px;text-align:center;font-size:14px}
.content{display:flex;flex-direction:column;justify-content:center;min-width:0;padding:32px clamp(26px,4.3vw,56px)}
.steps{display:flex;list-style:none;margin:0 0 32px;padding:0;gap:7px}
.steps li{flex:1;min-width:0;font-size:12px;color:var(--muted);font-weight:700}
.steps li:before{content:"";display:block;margin-bottom:8px;height:5px;background:var(--line);border-radius:12px}
.steps .active{color:var(--accent)}
.steps .done{color:var(--mint)}
.steps .active:before,.steps .done:before{background:currentColor}
h2{font-size:clamp(24px,3vw,31px);line-height:1.2;letter-spacing:-.9px;margin:0 0 20px;font-weight:800}
.lead{margin:0 0 19px;font-size:14px;color:var(--muted);line-height:1.55;overflow-wrap:anywhere}
.lead a{color:var(--accent);font-weight:700}
.tabs{display:flex;background:var(--page);padding:5px;border-radius:14px;margin-bottom:22px}
button,input{font:inherit}
button{border:0;cursor:pointer;font-weight:750;transition:background-color .16s}
button:focus-visible,a:focus-visible{outline:3px solid var(--mint);outline-offset:3px}
.tab{display:flex;align-items:center;justify-content:center;gap:8px;flex:1;font-size:14px;min-height:44px;border-radius:10px;background:transparent;color:var(--muted)}
.tab.active{color:#f1e8ff;background:var(--selected)}
.tab svg,footer svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;flex:none}
label{display:block;margin-bottom:18px;color:var(--ink);font-size:14px;font-weight:650}
input{display:block;width:100%;margin-top:7px;padding:14px 17px;min-height:54px;font-size:16px;font-weight:550;background:var(--page);border:1px solid var(--edge);border-radius:12px;outline:none;color:var(--ink)}
input:focus{border-color:var(--accent);box-shadow:0 0 0 2px #d2b6ff33}
input::placeholder{color:var(--muted)}
.btn{display:flex;justify-content:center;align-items:center;gap:12px;width:100%;min-height:54px;border-radius:12px;padding:12px;font-size:15px}
.primary{background:var(--primary);color:white}
.primary:after{content:"";width:19px;height:16px;background:currentColor;clip-path:polygon(0 44%,80% 44%,50% 9%,58% 0,100% 50%,58% 100%,50% 91%,80% 56%,0 56%)}
.primary:hover{background:var(--primary-hover)}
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
 .logo{width:40px;height:40px}.brand{font-size:29px}
 .cover{padding:0 20px;min-height:112px;border-right:0;border-bottom:1px solid var(--line)}
 .cover p{font-size:16px;text-align:left;max-width:58%}.cover small{display:none}
 .art{position:absolute;right:0;width:41%;max-width:148px}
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
 .plane{transform-box:fill-box;transform-origin:center;animation:glide 6s ease-in-out infinite}
 .art use[href="#spark"]{animation:twinkle 3.8s ease-in-out infinite}
 .art use[href="#spark"]:nth-of-type(2){animation-delay:-2.1s}
 .art use[href="#spark"]:nth-of-type(3){animation-delay:-1s}
 .art use[href="#spark"]:nth-of-type(4){animation-delay:-3s}
 .waves{animation:tide 8s ease-in-out infinite alternate}
 .orbit{stroke:#fff;stroke-dasharray:6 1317;stroke-linecap:round;animation:orbit 9s linear infinite}
 .step,#pane-phone,#pane-qr,.err.show{animation:reveal .35s ease-out both}
 .steps li:before{transition:background-color .4s}
 .tabs{position:relative;isolation:isolate}
 .tabs:before{content:"";position:absolute;inset:5px auto 5px 5px;width:calc(50% - 5px);background:var(--selected);border-radius:10px;z-index:-1;transition:transform .32s cubic-bezier(.22,.85,.32,1)}
 .tabs:has([data-tab=qr].active):before{transform:translateX(100%)}
 .tabs .tab.active{background:transparent}
 .primary{transition:transform .2s,background-color .2s}
 .primary:after{transition:transform .22s}
 .primary:hover:not(:disabled):after{transform:translateX(5px)}
 .primary:active:not(:disabled){transform:scale(.98)}
 .check{animation:pop .5s cubic-bezier(.18,1.5,.4,1) both}
 @keyframes arrive{from{opacity:0;transform:translateY(14px)}}
 @keyframes reveal{from{opacity:0;transform:translateY(7px)}}
 @keyframes glide{0%,100%{transform:translate(-4px,-3px) rotate(-2deg)}50%{transform:translate(6px,-16px) rotate(2deg)}}
 @keyframes twinkle{0%,100%{opacity:.4}45%{opacity:1}}
 @keyframes tide{from{transform:translate(-9px,9px)}to{transform:translate(12px,-12px)}}
 @keyframes orbit{to{stroke-dashoffset:-1323}}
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
    <img class="logo" src="/assets/logo.png?t=__TOKEN__" alt=""><div class="brand">lafix</div>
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
    <svg class="art" viewBox="0 0 400 370" aria-hidden="true">
      <defs>
        <radialGradient id="orb" cx=".33" cy=".24" r=".78">
          <stop stop-color="#e0caff"/><stop offset=".48" stop-color="#9e9cf2"/><stop offset=".84" stop-color="#5862c4"/><stop offset="1" stop-color="#3c4279"/>
        </radialGradient>
        <linearGradient id="fold" x2=".8" y2="1"><stop stop-color="#fefaff"/><stop offset="1" stop-color="#e5d7ff"/></linearGradient>
        <path id="spark" d="M0-30Q3-3 30 0Q3 3 0 30Q-3 3-30 0Q-3-3 0-30"/>
        <path id="wave" d="M-20 205Q90 305 213 215T425 124" fill="none"/>
      </defs>
      <g class="waves" stroke="#9284e8" opacity=".32" stroke-width="1.1">
        <use href="#wave" y="-36"/><use href="#wave" y="-28"/><use href="#wave" y="-20"/><use href="#wave" y="-12"/><use href="#wave" y="-4"/><use href="#wave" y="4"/><use href="#wave" y="12"/><use href="#wave" y="20"/><use href="#wave" y="28"/><use href="#wave" y="36"/>
      </g>
      <g transform="rotate(-24 200 185)">
        <ellipse cx="200" cy="185" rx="199" ry="57" fill="none" stroke="#9894e3" stroke-width="1.6"/>
        <ellipse class="orbit" cx="200" cy="185" rx="199" ry="57" fill="none" stroke="none" stroke-width="4" pathLength="1323"/>
        <circle cx="200" cy="185" r="118" fill="url(#orb)"/>
        <path d="M1 185a199 57 0 0 0 398 0" fill="none" stroke="#b1aaf9" stroke-width="2"/>
      </g>
      <g class="plane" transform="translate(0 -8)">
        <path fill="#6766b6" d="m153 191 20 66 38-38 61-96z"/>
        <path fill="#aba8f7" d="m173 257 5-48 40 7z"/>
        <path fill="url(#fold)" d="M104 174 281 104Q294 99 290 116L257 250Q254 261 244 254L178 209 260 133Q264 128 256 132L153 191 104 182Q94 179 104 174"/>
      </g>
      <use href="#spark" transform="translate(75 83)" fill="#ffbcda"/>
      <use href="#spark" transform="translate(333 259) scale(1.12)" fill="#9be6d3"/>
      <use href="#spark" transform="translate(298 53) scale(.55)" fill="#eadbff"/>
      <use href="#spark" transform="translate(95 302) scale(.52)" fill="#cbbdfc"/>
      <circle cx="48" cy="215" r="5" fill="#9be6d3"/><circle cx="348" cy="145" r="5" fill="#ffbcda"/>
    </svg>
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
    document.querySelector('meta[name="theme-color"]').content = theme === "light" ? "#f6f8fa" : "#0d1117";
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
