"""Exercise the existing-reader trial transition through verified web sign-in."""

import asyncio
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.account_database import Account, AccountBase, AccountSession, VerifiedSignupJob
from backend.account_web_review import WebRegistration, WebRegistrationNotice, web_access_allowed
from backend.account_web_runtime import mount_web_accounts, utc_now


class ExistingWebTrialTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(TemporaryDirectory())
        engine = create_async_engine(f"sqlite+aiosqlite:///{directory}/trials.sqlite")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(AccountBase.metadata.create_all)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.now = utc_now()
        self.enterContext(patch("backend.account_web_runtime.utc_now", side_effect=lambda: self.now))
        self.codes = {}
        self.signup_queued = Mock()
        self.reviewer = await self.create_account("reviewer")
        app = FastAPI()
        mount_web_accounts(
            app, sessions=self.sessions, secret=b"synthetic-test-only" * 2,
            send_code=self.deliver_code, origin="https://test",
            reviewer_ids=frozenset({self.reviewer.id}), signup_queued=self.signup_queued,
        )
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="https://test", headers={"Origin": "https://test"},
        ))

    async def create_account(self, name, store="web", active=True):
        async with self.sessions.begin() as session:
            account = Account(email=f"{name}@example.com", hashed_password="synthetic",
                              signup_store=store, is_verified=True, is_active=active)
            session.add(account)
        return account

    async def deliver_code(self, email, code):
        self.codes[email] = code

    async def request_code(self, email, mode="signin"):
        response = await self.client.post("/accounts/web/request-code", json={"email": email, "mode": mode})
        self.assertEqual(response.status_code, 202)
        return self.codes.pop(email, None)

    async def verify(self, email, code, mode="signin"):
        return await self.client.post("/accounts/web/verify-code", json={"email": email, "code": code, "mode": mode})

    async def sign_in(self, account):
        response = await self.verify(account.email, await self.request_code(account.email))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["new_account"])
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def counts(self, account_id):
        async with self.sessions() as session:
            counts = []
            for model, filter_column in (
                (WebRegistration, WebRegistration.account_id),
                (WebRegistrationNotice, WebRegistrationNotice.account_id),
                (VerifiedSignupJob, VerifiedSignupJob.account_id),
                (AccountSession, AccountSession.user_id),
            ):
                counts.append(await session.scalar(select(func.count()).select_from(model).where(
                    filter_column == account_id,
                )))
            return counts

    async def test_first_verified_sign_in_starts_one_trial_for_existing_account(self):
        account = await self.create_account("existing")
        self.assertEqual(await self.counts(account.id), [0, 0, 0, 0])
        code = await self.request_code(account.email)
        wrong_code = str((int(code) + 1) % 1_000_000).zfill(6)
        self.assertEqual((await self.verify(account.email, wrong_code)).status_code, 400)
        self.assertEqual(await self.counts(account.id), [0, 0, 0, 0])

        first_sign_in = self.now
        results = await asyncio.gather(self.verify(account.email, code), self.verify(account.email, code))
        self.assertEqual(sorted(response.status_code for response in results), [200, 409])
        self.assertEqual(await self.counts(account.id), [1, 1, 0, 1])
        self.now += timedelta(minutes=2)
        await self.sign_in(account)
        self.assertEqual(await self.counts(account.id), [1, 1, 0, 2])
        self.signup_queued.assert_not_called()
        async with self.sessions() as session:
            registration = await session.get(WebRegistration, account.id)
            self.assertEqual(registration.starts_at, first_sign_in)
            self.assertEqual(registration.ends_at, first_sign_in + timedelta(days=7))
            self.assertEqual(registration.decision, "pending")
            self.assertIsNotNone(await session.get(WebRegistrationNotice, (account.id, "admin_review")))

    async def test_existing_account_cutoffs_and_review_decisions(self):
        readers = {status: await self.create_account(status) for status in ("approved", "denied", "pending")}
        cutoff = self.now + timedelta(days=7)
        for reader in readers.values():
            await self.sign_in(reader)
        auth = await self.sign_in(self.reviewer)
        for decision in ("approved", "denied"):
            response = await self.client.post("/accounts/web/reviews", headers=auth, json={
                "account_id": str(readers[decision].id), "decision": decision, "reason": "Synthetic review",
            })
            self.assertEqual(response.status_code, 200)

        self.now = cutoff - timedelta(seconds=1)
        sessions = {status: await self.sign_in(reader) for status, reader in readers.items()}
        self.now = cutoff
        for status, reader in readers.items():
            with patch("backend.account_routes.datetime") as auth_clock:
                auth_clock.now.return_value = cutoff
                response = await self.client.get("/accounts/stay-connected", headers=sessions[status])
            self.assertEqual(response.status_code, 200 if status == "approved" else 401)
            async with self.sessions() as session:
                registration = await session.get(WebRegistration, reader.id)
                self.assertEqual(registration.ends_at, cutoff)
                self.assertEqual(registration.decision, status)
                self.assertEqual(await web_access_allowed(session, reader.id, cutoff), status == "approved")
            if status != "approved":
                self.assertIsNone(await self.request_code(reader.email))
        self.now += timedelta(minutes=2)
        await self.sign_in(readers["approved"])

    async def test_inactive_or_nonweb_accounts_do_not_start_a_web_trial(self):
        inactive = await self.create_account("inactive", active=False)
        self.assertIsNone(await self.request_code(inactive.email))
        self.assertEqual(await self.counts(inactive.id), [0, 0, 0, 0])
        store_reader = await self.create_account("store-reader", store="apple")
        await self.sign_in(store_reader)
        self.assertEqual(await self.counts(store_reader.id), [0, 0, 0, 1])

    async def test_new_signup_still_queues_one_trial_and_crm_job(self):
        email = "new-reader@example.com"
        response = await self.verify(email, await self.request_code(email, "signup"), "signup")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["new_account"])
        async with self.sessions() as session:
            account = await session.scalar(select(Account).where(Account.email == email))
        self.assertEqual(await self.counts(account.id), [1, 1, 1, 1])
        self.signup_queued.assert_called_once()
