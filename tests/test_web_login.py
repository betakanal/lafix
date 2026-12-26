"""Local browser login wizard: state machine, QR helper and HTTP guard."""

import asyncio
import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from herokutl.errors import (
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from herokutl.sessions import MemorySession

from heroku import web_login


API_ID = 123456
API_HASH = "0123456789abcdef0123456789abcdef"
USER = SimpleNamespace(
    id=777001,
    first_name="Test",
    last_name="User",
    username="test_user",
    phone="79990000000",
)


class FakeQRLogin:
    def __init__(self, client):
        self.client = client
        self.url = "tg://login?token=one"
        self.waits = 0
        self.recreates = 0

    async def wait(self, timeout=None):
        self.timeout = timeout
        self.waits += 1
        if self.waits == 1:
            raise asyncio.TimeoutError()
        if self.client.two_step:
            raise SessionPasswordNeededError(request=None)
        return self.client.user

    async def recreate(self):
        self.recreates += 1
        self.url = f"tg://login?token={self.recreates}"


class FakeClient:
    def __init__(self):
        self.session = MemorySession()
        self.connected = False
        self.two_step = True
        self.code = "12345"
        self.password = "secret"
        self.phone = None
        self.user = USER
        self.qr = None

    def is_connected(self):
        return self.connected

    async def connect(self):
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def send_code_request(self, phone):
        self.phone = phone

    async def sign_in(self, phone=None, code=None, password=None):
        if code is not None:
            if code != self.code:
                raise PhoneCodeInvalidError(request=None)
            if self.two_step:
                raise SessionPasswordNeededError(request=None)
            return self.user
        if password is not None:
            if password != self.password:
                raise PasswordHashInvalidError(request=None)
            return self.user
        raise AssertionError("unexpected sign_in call")

    async def get_me(self):
        return self.user

    async def __call__(self, request):
        return SimpleNamespace(hint="pet name")

    async def qr_login(self):
        self.qr = FakeQRLogin(self)
        return self.qr


class FakeDB:
    instances = []

    def __init__(self, client):
        self.client = client
        self.data = {}
        self.saved = False
        FakeDB.instances.append(self)

    async def init(self):
        pass

    def get(self, owner, key, default=None):
        return self.data.get(owner, {}).get(key, default)

    def set(self, owner, key, value):
        self.data.setdefault(owner, {})[key] = value
        return True

    def save(self):
        self.saved = True
        return True


class FakeHeroku:
    def __init__(self, with_token=True):
        self.api_token = (
            SimpleNamespace(ID=API_ID, HASH=API_HASH) if with_token else None
        )
        self.config = {}
        self.arguments = SimpleNamespace(web_host="127.0.0.1", web_port=0)
        self.conn = None
        self.proxy = None
        self._check_bot = AsyncMock(return_value=True)
        self.saved_calls = []
        self.clients = []

    def _get_api_token(self):
        api_id = self.config.get("api_id")
        api_hash = self.config.get("api_hash")
        self.api_token = (
            SimpleNamespace(ID=api_id, HASH=api_hash)
            if api_id and api_hash
            else None
        )

    def save_config_key(self, key, value):
        self.config[key] = value
        return True

    async def save_client_session(self, client, **kwargs):
        self.saved_calls.append((client, kwargs))


class QRCodeTest(unittest.TestCase):
    def test_qr_svg_is_valid_data_uri(self):
        uri = web_login.qr_svg("tg://login?token=abcdef")
        self.assertTrue(uri.startswith("data:image/svg+xml;base64,"))
        svg = base64.b64decode(uri.split(",", 1)[1]).decode()
        self.assertIn("<svg", svg)
        self.assertIn('fill="#ffffff"', svg)
        self.assertIn('<path d="M', svg)


class WizardFlowTest(unittest.IsolatedAsyncioTestCase):
    def make_wizard(self, with_token=True):
        FakeDB.instances = []
        heroku = FakeHeroku(with_token=with_token)
        wizard = web_login.WebLoginWizard(heroku)
        wizard.client_factory = FakeClient
        return heroku, wizard

    async def test_api_validation_and_save(self):
        heroku, wizard = self.make_wizard(with_token=False)
        self.assertEqual(wizard.state()["step"], "api")

        with self.assertRaises(web_login.LoginError):
            await wizard.submit_api("abc", API_HASH)
        with self.assertRaises(web_login.LoginError):
            await wizard.submit_api("123", "short")
        with self.assertRaises(web_login.LoginError):
            await wizard.submit_api("123", "z" * 32)

        def save_key(key, value):
            heroku.config[key] = value
            return True

        with patch("heroku.main.save_config_key", side_effect=save_key):
            await wizard.submit_api(" 123456 ", API_HASH.upper())
        self.assertEqual(wizard.step, "phone")
        self.assertEqual(heroku.config, {"api_id": 123456, "api_hash": API_HASH})
        self.assertEqual(heroku.api_token.ID, 123456)
        self.assertEqual(heroku.api_token.HASH, API_HASH)

    async def test_phone_code_password_bot_flow(self):
        heroku, wizard = self.make_wizard()
        self.assertEqual(wizard.step, "phone")

        with self.assertRaises(web_login.LoginError):
            await wizard.submit_phone("12")
        with self.assertRaises(web_login.LoginError):
            await wizard.submit_code("12345")  # no code requested yet

        await wizard.submit_phone("+7 (999) 000-00-00")
        self.assertEqual(wizard.step, "code")
        self.assertEqual(wizard.phone, "79990000000")
        self.assertEqual(wizard.state()["phone"], "79990000000")

        with self.assertRaises(web_login.LoginError):
            await wizard.submit_code("00000")
        self.assertEqual(wizard.step, "code")

        with patch("heroku.database.Database", FakeDB):
            await wizard.submit_code("123-45")
        self.assertEqual(wizard.step, "password")
        self.assertEqual(wizard.state()["password_hint"], "pet name")

        with self.assertRaises(web_login.LoginError):
            await wizard.submit_password("wrong")
        with patch("heroku.database.Database", FakeDB):
            await wizard.submit_password("secret")
        self.assertEqual(wizard.step, "bot")
        self.assertTrue(wizard.state()["bot_suggestion"].endswith("_bot"))

        with self.assertRaises(web_login.LoginError):
            await wizard.submit_bot("bad name")
        heroku._check_bot = AsyncMock(return_value=False)
        with self.assertRaises(web_login.LoginError):
            await wizard.submit_bot("my_lafix_bot")
        heroku._check_bot = AsyncMock(return_value=True)
        await wizard.submit_bot("@my_lafix_bot")
        self.assertEqual(wizard.step, "done")
        self.assertTrue(wizard.state()["done"])
        self.assertEqual(wizard.state()["user"]["id"], 777001)
        self.assertEqual(
            FakeDB.instances[-1].data["heroku.inline"]["custom_bot"], "my_lafix_bot"
        )
        self.assertTrue(FakeDB.instances[-1].saved)
        await asyncio.sleep(0.6)
        self.assertTrue(wizard.done_event.is_set())

    async def test_existing_bot_skips_bot_step(self):
        heroku, wizard = self.make_wizard()

        def make_db(client):
            db = FakeDB(client)
            db.data["heroku.inline"] = {"custom_bot": "already_bot"}
            return db

        with patch("heroku.database.Database", make_db):
            await wizard.submit_phone("+79990000000")
            await wizard.submit_code("12345")
            self.assertEqual(wizard.step, "password")
            await wizard.submit_password("secret")
        self.assertEqual(wizard.step, "done")
        heroku._check_bot.assert_not_awaited()

    async def test_api_rejection_returns_to_settings(self):
        for method in ("qr_login", "send_code_request"):
            _, wizard = self.make_wizard()
            client = await wizard._ensure_client()
            setattr(client, method, AsyncMock(side_effect=web_login.ApiIdInvalidError(request=None)))
            with self.assertRaisesRegex(web_login.LoginError, "API ID"):
                if method == "qr_login":
                    await wizard.start_qr()
                else:
                    await wizard.submit_phone("79990000000")
            self.assertEqual(wizard.step, "api")
            self.assertFalse(client.connected)
            self.assertIsNone(wizard.client)
            self.assertNotIn("api_hash", wizard.state())

    async def test_qr_reports_request_failure(self):
        _, wizard = self.make_wizard()
        client = await wizard._ensure_client()
        client.qr_login = AsyncMock(side_effect=ConnectionError())
        with self.assertRaisesRegex(web_login.LoginError, "Нет связи"):
            await wizard.start_qr()
        self.assertIsNone(wizard.state()["qr"])
        self.assertIsNone(wizard._qr_task)

    async def test_qr_recreates_and_asks_password(self):
        heroku, wizard = self.make_wizard()
        await wizard.start_qr()
        self.assertEqual(wizard.step, "qr")
        first = wizard.state()["qr"]
        self.assertTrue(first.startswith("data:image/svg+xml;base64,"))

        for _ in range(10):
            await asyncio.sleep(0.01)
            if wizard.step == "password":
                break
        self.assertEqual(wizard.step, "password")
        self.assertEqual(wizard.client.qr.recreates, 1)
        self.assertIsNone(wizard.client.qr.timeout)
        self.assertIsNone(wizard.state()["qr"])

        with patch("heroku.database.Database", FakeDB):
            await wizard.submit_password("secret")
        self.assertEqual(wizard.step, "bot")

        await wizard.cancel_qr()  # no-op outside the QR step
        self.assertEqual(wizard.step, "bot")

    async def test_qr_cancel_returns_to_phone(self):
        heroku, wizard = self.make_wizard()
        heroku._check_bot = AsyncMock(return_value=True)
        await wizard.start_qr()
        self.assertEqual(wizard.step, "qr")
        await wizard.cancel_qr()
        self.assertEqual(wizard.step, "phone")
        self.assertIsNone(wizard.state()["qr"])
        self.assertTrue(wizard._qr_task is None or wizard._qr_task.done())
        await asyncio.sleep(0.02)
        self.assertEqual(wizard.step, "phone")

    async def test_close_disconnects_client(self):
        heroku, wizard = self.make_wizard()
        await wizard.submit_phone("+79990000000")
        client = wizard.client
        self.assertTrue(client.connected)
        await wizard.close()
        self.assertFalse(client.connected)
        self.assertIsNone(wizard.client)


class WebAppTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer

        FakeDB.instances = []
        self.heroku = FakeHeroku()
        self.wizard = web_login.WebLoginWizard(self.heroku)
        self.wizard.client_factory = FakeClient
        self.token = "secret-token"
        self.server = TestServer(
            web_login.build_app(self.wizard, self.token), host="127.0.0.1"
        )
        self.http = TestClient(self.server)
        await self.http.start_server()

    async def asyncTearDown(self):
        await self.http.close()

    async def test_index_requires_token(self):
        resp = await self.http.get("/")
        self.assertEqual(resp.status, 403)
        await resp.text()

        resp = await self.http.get("/?t=wrong")
        self.assertEqual(resp.status, 403)
        await resp.text()

        resp = await self.http.get(f"/?t={self.token}")
        self.assertEqual(resp.status, 200)
        body = await resp.text()
        self.assertIn("lafix", body)
        self.assertIn(self.token, body)
        self.assertNotIn("__TOKEN__", body)

    async def test_api_requires_token_header(self):
        resp = await self.http.get("/api/state")
        self.assertEqual(resp.status, 403)
        await resp.json()

        resp = await self.http.get(
            "/api/state", headers={"X-Login-Token": "wrong"}
        )
        self.assertEqual(resp.status, 403)
        await resp.json()

        resp = await self.http.get(
            "/api/state", headers={"X-Login-Token": self.token}
        )
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["state"]["step"], "phone")

    async def test_post_validation_error_is_json(self):
        headers = {"X-Login-Token": self.token}
        resp = await self.http.post(
            "/api/phone", json={"phone": "1"}, headers=headers
        )
        self.assertEqual(resp.status, 400)
        data = await resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("номер", data["error"].lower())
        self.assertEqual(data["state"]["step"], "phone")

        resp = await self.http.post("/api/phone", data="not-json", headers=headers)
        self.assertEqual(resp.status, 400)
        await resp.json()

    async def test_phone_to_code_step(self):
        headers = {"X-Login-Token": self.token}
        resp = await self.http.post(
            "/api/phone", json={"phone": "+7 999 000-00-00"}, headers=headers
        )
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["state"]["step"], "code")
        self.assertEqual(data["state"]["phone"], "79990000000")

    async def test_logo_route(self):
        resp = await self.http.get(f"/assets/logo.png?t={self.token}")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.content_type, "image/png")
        await resp.read()

    async def test_local_font(self):
        resp = await self.http.get(f"/assets/manrope.woff2?t={self.token}")
        self.assertEqual(resp.status, 200)
        self.assertTrue((await resp.read()).startswith(b"wOF2"))


class MainIntegrationTest(unittest.TestCase):
    def test_web_login_arguments(self):
        import sys

        from heroku import main as main_module

        with patch.object(
            sys,
            "argv",
            ["heroku", "--web-login", "--web-host", "0.0.0.0", "--web-port", "9090"],
        ):
            args = main_module.parse_arguments()
        self.assertTrue(args.web_login)
        self.assertEqual(args.web_host, "0.0.0.0")
        self.assertEqual(args.web_port, 9090)

        with patch.object(sys, "argv", ["heroku"]):
            args = main_module.parse_arguments()
        self.assertFalse(args.web_login)
        self.assertEqual(args.web_host, "127.0.0.1")
        self.assertEqual(args.web_port, 8080)

    def test_initial_setup_web_login_bypasses_tty(self):
        import asyncio
        from heroku import main as main_module

        heroku = object.__new__(main_module.Heroku)
        heroku.arguments = SimpleNamespace(no_auth=False, web_login=True, tty=False)
        with patch("heroku.web_login.run", AsyncMock(return_value="W")) as run:
            result = asyncio.run(heroku._initial_setup())
        self.assertEqual(result, "W")
        run.assert_awaited_once_with(heroku)

    def test_initial_setup_without_tty_suggests_web_login(self):
        import asyncio
        from heroku import main as main_module

        heroku = object.__new__(main_module.Heroku)
        heroku.arguments = SimpleNamespace(no_auth=False, web_login=False, tty=False)
        with patch.object(main_module.sys.stdin, "isatty", return_value=False):
            with self.assertRaises(RuntimeError):
                asyncio.run(heroku._initial_setup())


if __name__ == "__main__":
    unittest.main()
