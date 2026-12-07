"use client";

import { accountApiUrl } from "../lib/accountApi";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

export const publicWebAccounts = process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS === "1";
export const accountsEnabled = publicWebAccounts || process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS === "1";

export const readerSessionRequired = publicWebAccounts || process.env.NEXT_PUBLIC_BTA_REQUIRE_READER_SESSION === "1";

export type BtaSession = { token: string; accountId: string; email: string; signupStore: string; remainingSeconds?: number };

const SessionContext = createContext<{
  draftQuestion: string;
  setDraftQuestion: (question: string) => void;
  session: BtaSession | null;
  setSession: (session: BtaSession | null) => void;
} | null>(null);

function SubscriberInactivity({ token, onExpire, remainingSeconds = 1800 }: { token: string; onExpire: () => void; remainingSeconds?: number }) {
  const [warning, setWarning] = useState(false);

  useEffect(() => {
    let deadline = Date.now() + remainingSeconds * 1_000;
    let lastRequest = Date.now();
    let active = true;

    async function recordActivity(event: Event) {
      if (!event.isTrusted && event.type !== "bta-stay-signed-in") return;
      const now = Date.now();
      if (now >= deadline) {
        onExpire();
        return;
      }
      if (event.type !== "bta-stay-signed-in" && now - lastRequest < 30_000) return;
      lastRequest = now;
      try {
        const response = await fetch(accountApiUrl(`/accounts/subscriber-activity`)!, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!active) return;
        if (response.status === 401) {
          onExpire();
        } else if (response.ok) {
          const { idle_seconds } = await response.json();
          if (!active) return;
          deadline = Math.max(deadline, now + idle_seconds * 1_000);
          setWarning(false);
        }
      } catch {
        // Keep the existing deadline if the server cannot confirm activity.
      }
    }

    function checkDeadline() {
      const remaining = deadline - Date.now();
      if (remaining <= 0) onExpire();
      else setWarning(remaining <= 120_000);
    }

    const timer = window.setInterval(checkDeadline, 1_000);
    window.addEventListener("pointerdown", recordActivity);
    window.addEventListener("keydown", recordActivity);
    window.addEventListener("bta-stay-signed-in", recordActivity);
    document.addEventListener("visibilitychange", checkDeadline);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", recordActivity);
      window.removeEventListener("keydown", recordActivity);
      window.removeEventListener("bta-stay-signed-in", recordActivity);
      document.removeEventListener("visibilitychange", checkDeadline);
    };
  }, [token, onExpire, remainingSeconds]);

  return warning ? (
    <div className="mx-auto w-full max-w-4xl bg-blue-50 p-4 text-blue-950">
      <p role="status">You’ll be signed out soon because BTA has been inactive.</p>
      <button type="button" className="bta-button"
        onClick={() => window.dispatchEvent(new Event("bta-stay-signed-in"))}>Stay signed in</button>
    </div>
  ) : null;
}

export function AccountSessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<BtaSession | null>(null);
  const [draftQuestion, setDraftQuestion] = useState("");
  const expire = useCallback(() => setSession(null), []);
  useEffect(() => {
    if (!publicWebAccounts) return;
    const controller = new AbortController();
    const url = accountApiUrl("/accounts/web/restore-session");
    if (!url) return;
    void fetch(url, { method: "POST", credentials: "include", cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) return;
        const restored = await response.json();
        if (controller.signal.aborted) return;
        setSession((current) => current ?? {
          token: restored.access_token,
          accountId: restored.account_id,
          email: restored.email,
          signupStore: restored.signup_store === "web" ? "Web" : "Unknown",
          remainingSeconds: restored.remaining_seconds,
        });
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);
  return (
    <SessionContext.Provider value={{ session, setSession, draftQuestion, setDraftQuestion }}>
      {session && (session.email === "subscriber-preview@example.com" || session.signupStore === "Web") && (
        <SubscriberInactivity key={session.token} token={session.token} remainingSeconds={session.remainingSeconds} onExpire={expire} />
      )}
      {children}
    </SessionContext.Provider>
  );
}

export function useAccountSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("Account session provider is missing.");
  return session;
}

export function AccountHeaderAction() {
  const { session, setSession } = useAccountSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function signOut() {
    if (!session) return;
    setBusy(true);
    setError(false);
    try {
      const response = await fetch(accountApiUrl(`/accounts/logout`)!, {
        method: "POST",
        credentials: publicWebAccounts ? "include" : "same-origin",
        headers: { Authorization: `Bearer ${session.token}` },
      });
      if (!response.ok && response.status !== 401) throw new Error();
      setSession(null);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  if (!accountsEnabled) return null;
  const actionClass = "inline-flex min-h-11 items-center rounded px-2 text-sm font-medium text-blue-800 hover:underline focus-visible:outline-2 focus-visible:outline-blue-600 sm:px-3 sm:text-base";
  return (
    <div className="col-start-3 row-start-1 justify-self-end">
      {session ? (
        <button className={actionClass} type="button" disabled={busy} onClick={() => void signOut()}>
          Sign out
        </button>
      ) : (
        <details className="relative">
          <summary className={actionClass + " cursor-pointer"}>Sign in</summary>
          <div className="absolute right-0 z-50 grid min-w-32 rounded border bg-white p-2 shadow">
            <Link className={actionClass} href="/sign-in">Sign in</Link>
            <Link className={actionClass} href="/sign-in?mode=signup">Sign up</Link>
          </div>
        </details>
      )}
      {error && <p role="alert" className="text-sm text-red-800">Sign-out failed. Try again.</p>}
    </div>
  );
}
