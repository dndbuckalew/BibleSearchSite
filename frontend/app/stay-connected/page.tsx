"use client";

import { accountApiUrl } from "../lib/accountApi";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import AudiencePrompt, { type AudienceFormData } from "../components/audience/AudiencePrompt";
import { accountsEnabled, useAccountSession, type BtaSession } from "../components/AccountSession";
import AccountProfile, { type ProfileSettings } from "./AccountProfile";
import WorkspaceHome from "../components/WorkspaceHome";

async function accountRequest(token: string, action: string, data?: Partial<AudienceFormData> | (Partial<ProfileSettings> & { finish_onboarding: boolean })) {
  const response = await fetch(accountApiUrl(`/accounts/${action}`)!, {
    method: data ? "PUT" : "GET",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) throw new Error("Account request failed.");
  return response.json();
}

function ProfileContent({ session }: {
  session: BtaSession;
}) {
  const router = useRouter();
  const [data, setData] = useState<{ profile: Partial<AudienceFormData>; settings: ProfileSettings } | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [startWithProfile, setStartWithProfile] = useState(false);

  useEffect(() => {
    let active = true;
    setStartWithProfile(new URLSearchParams(window.location.search).get("setup") === "profile");
    Promise.all([
      accountRequest(session.token, "stay-connected"),
      accountRequest(session.token, "settings"),
    ]).then(([profile, settings]) => {
      if (active) setData({ profile, settings });
    }).catch(() => {
      if (active) setError(true);
    });
    return () => { active = false; };
  }, [session.token, attempt]);

  if (error) return (
    <div>
      <p role="alert">We couldn’t load your account.</p>
      <button className="rounded bg-blue-700 px-4 py-3 text-white" onClick={() => {
        setError(false);
        setAttempt((value) => value + 1);
      }}>Try again</button>
    </div>
  );

  if (!data) return <p role="status">Loading your account…</p>;

  return (
    <AccountProfile initial={data.profile} accountId={session.accountId} signupStore={session.signupStore} initialSettings={data.settings} startWithProfile={startWithProfile}
      skipSetup={async (settings) => {
        const saved = await accountRequest(session.token, "settings", { ai_mode: settings.ai_mode, finish_onboarding: true });
        if (!saved.onboarding_complete) throw new Error("Setup was not completed.");
        router.push("/");
      }}
      saveProfile={async (profile) => { await accountRequest(session.token, "stay-connected", profile); }}
      saveSettings={async (settings, finish_onboarding) => {
        const saved = await accountRequest(session.token, "settings", { ...settings, finish_onboarding });
        if (finish_onboarding && !saved.onboarding_complete) throw new Error("Setup was not completed.");
      }} />
  );
}

export default function StayConnectedPage() {
  const { session } = useAccountSession();
  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      <WorkspaceHome />
      <h2 className="text-3xl font-bold text-center mb-4">
        {accountsEnabled ? "Your BTA Account" : "Stay Connected"}
      </h2>
      {accountsEnabled ? (
        <section className="mx-auto max-w-xl">
          {session ? <ProfileContent key={session.token} session={session} />
            : <div className="space-y-3 text-center">
                <p>Sign in to view your profile and settings.</p>
                <Link href="/sign-in" className="inline-flex min-h-11 items-center rounded bg-blue-700 px-4 py-2 font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700">
                  Sign in
                </Link>
              </div>}
        </section>
      ) : (
        <>
          <p className="mb-8 text-center text-neutral-700">
            Receive updates about Bible Therapy Assistant™, future resources,
            Bible studies, and ministry news from TAD Concepts.
          </p>
          <AudiencePrompt />
        </>
      )}
    </div>
  );
}
