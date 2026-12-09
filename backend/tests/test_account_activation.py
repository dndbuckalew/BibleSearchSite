"""Validate production activation switches and persistent sessions without provider calls."""

import asyncio
import importlib.util
import os
import re
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from backend.account_web_runtime import REMEMBER_COOKIE, utc_now
from backend.account_routes import SUBSCRIBER_IDLE_LIMIT


ORIGIN = "https://reader.example.com"
EMAIL = "synthetic-reader@example.com"


class AccountActivationTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.settings = {
            "OPENAI_API_KEY": "offline-test",
            "FLY_APP_NAME": "biblesearchsite",
            "BTA_PUBLIC_WEB_ACCOUNTS": "1",
            "BTA_LOCAL_ACCOUNT_TESTS": "0",
            "BTA_STAGE_ACCOUNT_PREVIEW": "0",
            "BTA_WEB_ACCOUNT_DB": str(Path(directory) / "accounts.sqlite"),
            "BTA_WEB_REQUIRE_VOLUME": "0",
            "BTA_WEB_ORIGIN": ORIGIN,
            "BTA_WEB_CODE_SECRET": "synthetic-test-key-" * 3,
            "BTA_WEB_REVIEWER_IDS": "",
            "BTA_WEB_REVIEW_INBOX": "reviewer@example.com",
            "BTA_WEB_SMTP_HOST": "smtp.example.com",
            "BTA_WEB_SMTP_FROM": "sender@example.com",
            "BTA_WEB_SMTP_USERNAME": "sender@example.com",
            "BTA_WEB_SMTP_PASSWORD": "synthetic-test-only",
            "HUBSPOT_ACCESS_TOKEN": "synthetic-test-only",
            "BTA_WEB_HUBSPOT_SOURCE_VALUE": "Web",
            "BTA_WEB_OUTBOX_DELIVERY_ENABLED": "0",
        }
        self.smtp = self.enterContext(patch("backend.account_web_runtime.smtplib.SMTP_SSL"))
        self.crm = self.enterContext(patch("backend.account_web_runtime.deliver_verified_signups"))

    def app(self, **switches):
        spec = importlib.util.spec_from_file_location(
            "bta_activation_fixture", Path(__file__).resolve().parents[1] / "main.py",
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, self.settings | switches):
            spec.loader.exec_module(module)
        return module.app

    def client(self, app):
        return AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN})

    async def verify_from_inbox(self, client, mode):
        requested = await client.post("/accounts/web/request-code", json={"email": EMAIL, "mode": mode})
        self.assertEqual(requested.status_code, 202)
        message = self.smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        code = re.search(r"\b\d{6}\b", message.get_content()).group()
        return await client.post("/accounts/web/verify-code", json={
            "email": EMAIL, "mode": mode, "code": code, "remember_session": True,
        })

    async def test_preparation_allows_legacy_search_and_blocks_signup(self):
        app = self.app(BTA_REQUIRE_READER_SESSION="0", BTA_WEB_SIGNUP_ENABLED="0")
        async with app.router.lifespan_context(app), self.client(app) as client:
            for _ in range(100):
                if (await client.get("/health/accounts")).status_code == 200:
                    break
                await asyncio.sleep(.01)
            else:
                self.fail("Account worker did not report ready")
            for action in ("request-code", "verify-code"):
                response = await client.post("/accounts/web/" + action, json={
                    "email": EMAIL, "mode": "signup", "code": "000000",
                })
                self.assertEqual(response.status_code, 503)
            self.assertEqual((await client.post("/api/query", json={})).status_code, 422)
            self.smtp.assert_not_called()
            self.crm.assert_not_called()

    async def test_account_survives_restart_and_cookie_obeys_session_access(self):
        switches = {"BTA_REQUIRE_READER_SESSION": "1", "BTA_WEB_SIGNUP_ENABLED": "1"}
        app = self.app(**switches)
        async with app.router.lifespan_context(app), self.client(app) as client:
            for path in ("/api/query", "/api/results", "/api/results/stream"):
                self.assertEqual((await client.post(path, json={})).status_code, 401)
            self.assertEqual((await client.get("/api/scripture/options")).status_code, 200)
            signed_up = await self.verify_from_inbox(client, "signup")
            self.assertEqual(signed_up.status_code, 200)
            self.assertTrue(signed_up.json()["new_account"])
            cookie_header = signed_up.headers["set-cookie"].lower()
            for attribute in ("secure", "httponly", "samesite=strict", "max-age=3600"):
                self.assertIn(attribute, cookie_header)
            token = signed_up.cookies[REMEMBER_COOKIE]
            auth = {"Authorization": f"Bearer {token}"}
            me = await client.get("/accounts/me", headers=auth)
            account_id = me.json()["id"]
            self.assertEqual((await client.get("/accounts/web/reviews", headers=auth)).status_code, 403)
            self.assertEqual((await client.post("/api/query", headers=auth, json={})).status_code, 422)
            self.assertEqual((await client.put("/accounts/stay-connected", headers=auth, json={
                "firstName": "Synthetic", "lastName": "Reader",
            })).status_code, 200)
            self.assertEqual((await client.put("/accounts/settings", headers=auth, json={
                "ai_mode": "builtin", "question_history": "none", "result_download": "prompt",
            })).status_code, 200)

        restarted = self.app(**switches)
        async with restarted.router.lifespan_context(restarted), self.client(restarted) as client:
            client.cookies.set(REMEMBER_COOKIE, token)
            restored = await client.post("/accounts/web/restore-session")
            self.assertEqual(restored.status_code, 200)
            self.assertEqual(restored.json()["account_id"], account_id)
            profile = await client.get("/accounts/stay-connected", headers=auth)
            self.assertEqual(profile.json()["firstName"], "Synthetic")
            settings = await client.get("/accounts/settings", headers=auth)
            self.assertEqual(settings.json()["result_download"], "prompt")
            session_id = (await client.get("/accounts/sessions", headers=auth)).json()[0]["id"]
            with patch("backend.account_routes.datetime") as clock:
                clock.now.return_value = utc_now() + SUBSCRIBER_IDLE_LIMIT
                self.assertEqual((await client.post("/accounts/web/restore-session")).status_code, 401)
            self.assertEqual((await client.delete("/accounts/sessions/" + session_id, headers=auth)).status_code, 204)
            client.cookies.set(REMEMBER_COOKIE, token)
            self.assertEqual((await client.post("/accounts/web/restore-session")).status_code, 401)
            self.assertEqual((await client.post("/api/results/stream", headers=auth, json={})).status_code, 401)
            with patch("backend.account_web_runtime.utc_now", return_value=utc_now() + timedelta(seconds=61)):
                returning = await self.verify_from_inbox(client, "signin")
            self.assertFalse(returning.json()["new_account"])
            returning_token = returning.cookies[REMEMBER_COOKIE]
            returning_auth = {"Authorization": f"Bearer {returning_token}"}
            logged_out = await client.post("/accounts/logout", headers=returning_auth)
            self.assertEqual(logged_out.status_code, 204)
            client.cookies.set(REMEMBER_COOKIE, returning_token)
            self.assertEqual((await client.post("/accounts/web/restore-session")).status_code, 401)
        self.crm.assert_not_called()
