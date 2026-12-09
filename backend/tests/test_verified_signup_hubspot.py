"""Exercise the account-to-CRM flow without a password or a live CRM request."""

import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from requests import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.account_database import Account, AccountBase, AccountDatabase, AccountSession, VerifiedSignupJob
from backend.account_routes import AccountSessionStrategy, StayConnectedProfile, build_account_router
from backend.account_signup_sync import deliver_verified_signups
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
from backend.platform.integrations.hubspot import hubspot_service


class VerifiedSignupHubSpotTest(IsolatedAsyncioTestCase):
    async def test_existing_contact_is_linked_once_and_prefilled_after_retry(self):
        email = "reader@example.com"
        contact = {
            "email": email,
            "firstname": "Demo",
            "lastname": "Reader",
            "city": "Example City",
            "source": "BTA-AUDIENCE-PROMPT",
            "consent": "false",
            "bta_original_signup_store": "Microsoft Store",
        }
        mutations = []
        attempts = 0

        def response(status, payload=None):
            import json
            result = Response()
            result.status_code = status
            result._content = json.dumps(payload or {}).encode()
            return result

        def lookup(_url, *, params, **_options):
            if params["idProperty"] == "bta_account_id" and not contact.get("bta_account_id"):
                return response(404)
            return response(200, {"id": "fixture-contact", "properties": dict(contact)})

        def update(_url, *, json, **_options):
            nonlocal attempts
            attempts += 1
            properties = json["properties"]
            mutations.append(properties)
            contact.update(properties)
            # The CRM committed the change, but the first response was lost.
            raise hubspot_service.requests.ConnectionError("Synthetic transport failure")

        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(AccountBase.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        adapter = hubspot_service.HubSpotService()
        adapter.access_token = "synthetic-fixture"

        async def read_profile(account):
            fields = await asyncio.to_thread(
                adapter.read_verified_account_profile, email=account.email, account_id=str(account.id)
            )
            return StayConnectedProfile.model_validate(fields)

        async def signup_store(_request):
            return "apple"

        async def reject_mail(_email, _token):
            self.fail("This test should not send mail")

        app = FastAPI()
        app.include_router(build_account_router(
            sessions,
            verification_secret="synthetic-verification-" * 3,
            recovery_secret="synthetic-recovery-" * 3,
            resolve_signup_store=signup_store,
            send_verification=reject_mail,
            send_recovery=reject_mail,
            read_profile=read_profile,
        ))

        with (
            patch.object(hubspot_service.requests, "get", side_effect=lookup) as get,
            patch.object(hubspot_service.requests, "patch", side_effect=update),
            patch.object(hubspot_service.requests, "post") as create,
        ):
            async with sessions() as session:
                users = AccountDatabase(session, Account)
                account = await users.create({
                    "email": email, "hashed_password": "synthetic-no-password", "signup_store": "apple",
                })
                stores = {"apple": "Apple App Store"}
                self.assertEqual(await deliver_verified_signups(sessions, adapter, stores), 0)
                get.assert_not_called()

                await users.update(account, {"is_verified": True})
                token = await AccountSessionStrategy(
                    SQLAlchemyAccessTokenDatabase(session, AccountSession), lifetime_seconds=60
                ).write_token(account)
                account_id = str(account.id)

            self.assertEqual(await deliver_verified_signups(sessions, adapter, stores), 0)
            self.assertEqual(await deliver_verified_signups(sessions, adapter, stores), 1)
            self.assertEqual(await deliver_verified_signups(sessions, adapter, stores), 0)
            self.assertEqual(attempts, 1)
            self.assertEqual(mutations, [{"bta_account_id": account_id}])
            create.assert_not_called()

            async with sessions() as session:
                self.assertEqual(
                    await session.scalar(select(func.count()).select_from(VerifiedSignupJob)), 1
                )
                job = await session.scalar(select(VerifiedSignupJob))
                self.assertIsNotNone(job.delivered_at)

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                self.assertEqual((await client.get("/accounts/stay-connected")).status_code, 401)
                profile = await client.get(
                    "/accounts/stay-connected", headers={"Authorization": f"Bearer {token}"}
                )
                self.assertEqual(profile.status_code, 200)
                self.assertEqual(profile.json()["firstName"], "Demo")
                self.assertEqual(profile.json()["city"], "Example City")
                self.assertEqual(profile.json()["email"], email)
                self.assertFalse(profile.json()["consent"])

        self.assertEqual(contact["source"], "BTA-AUDIENCE-PROMPT")
        self.assertEqual(contact["bta_original_signup_store"], "Microsoft Store")
        self.assertEqual(contact["consent"], "false")
