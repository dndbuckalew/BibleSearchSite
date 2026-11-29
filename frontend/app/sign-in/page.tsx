"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { accountsEnabled, useAccountSession } from "../components/AccountSession";
import WorkspaceHome from "../components/WorkspaceHome";

const storeLabels: Record<string, string> = {
  apple: "Apple App Store",
  google: "Google Play",
  microsoft: "Microsoft Store",
};

const showDemoProfile = process.env.NEXT_PUBLIC_BTA_LOCAL_PROFILE_PREVIEW === "1";

async function submitAccountAction(action: string, body: Record<string, string>) {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!base) throw new Error("Account service unavailable");
  const response = await fetch(`${base}/accounts/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("Account request failed");
}

export default function SignInPage() {
  const router = useRouter();
  const { session, setSession } = useAccountSession();
  const [mode, setMode] = useState<"signup" | "signin">("signin");
  const [email, setEmail] = useState("");
  const [phase, setPhase] = useState<"register" | "verify" | "complete">("register");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewCode, setPreviewCode] = useState("");

  async function finishSignIn(token: string) {
    const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}/accounts/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) throw new Error("Couldn't load account.");
    const account = await response.json();
    setSession({ token, accountId: account.id, email: account.email, signupStore: storeLabels[account.signup_store] ?? "Unknown" });
    router.push("/stay-connected");
  }

  async function run(action: () => Promise<void>, failure: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  function sendVerification() {
    return run(async () => {
      await submitAccountAction("request-verify-token", { email });
      setMessage("If the account can be verified, a verification message has been requested.");
    }, "We couldn't request a verification message. Please try again.");
  }

  function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    void run(async () => {
      await submitAccountAction("register", { email, password });
      setPhase("verify");
      try {
        await submitAccountAction("request-verify-token", { email });
        setMessage("Registration complete. Check for your verification message.");
      } catch {
        setError("Your account was created. Use Resend verification to try again.");
      }
    }, "We couldn't create your account. Check your email and password or request verification for an existing signup.");
  }

  function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("token") ?? "").trim();
    void run(async () => {
      await submitAccountAction("verify", { token });
      setPhase("complete");
      setMessage("Your email is verified.");
    }, "We couldn't verify your email. Check the verification token or request a new one.");
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    void run(async () => {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}/accounts/login`, {
        method: "POST",
        body: new URLSearchParams({ username: email, password }),
      });
      if (!response.ok) throw new Error();
      const token = (await response.json()).access_token as string;
      await finishSignIn(token);
    }, "We couldn't sign you in. Check your email and password.");
  }

  function openDemoProfile() {
    void run(async () => {
      const response = await fetch(
        `${process.env.NEXT_PUBLIC_API_BASE_URL}/accounts/local-demo-session`, { method: "POST" },
      );
      if (!response.ok) throw new Error();
      const token = (await response.json()).access_token as string;
      await finishSignIn(token);
    }, "We couldn't open the local demo profile. Please try again.");
  }

  function requestPreviewCode() {
    void run(async () => {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}/accounts/local-subscriber-code`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (response.status === 429) {
        setError("Wait 15 seconds before requesting another code.");
        return;
      }
      if (!response.ok) throw new Error();
      setPreviewCode((await response.json()).preview_code);
    }, "Use the sample email and try again.");
  }

  function verifyPreviewCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = new FormData(event.currentTarget).get("code");
    void run(async () => {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL}/accounts/local-subscriber-verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, code }),
      });
      if (!response.ok) throw new Error();
      await finishSignIn((await response.json()).access_token);
    }, "That code is invalid or expired. Check the six digits or request a new code.");
  }

  if (!accountsEnabled) return <p>Sign-in is unavailable.</p>;

  return (
    <div className="mx-auto max-w-xl px-4 py-8">
      <WorkspaceHome />
      <h2 className="mb-5 text-3xl font-bold">Sign in</h2>
      {session ? <p>You are signed in as {session.email}.</p> : (
        <>
          {showDemoProfile && (
            <section className="space-y-4" aria-labelledby="email-code-preview">
              <h3 id="email-code-preview" className="font-semibold">Sign in with an email code</h3>
              <p className="text-sm text-neutral-700">Local preview. Use the sample email and code shown below. This preview sends no emails.</p>
              {previewCode ? (
                <form key={previewCode} className="grid gap-4" onSubmit={verifyPreviewCode}>
                  <p>In the live app, BTA sends the code to {email}. For this preview, enter <strong>{previewCode}</strong>.</p>
                  <label className="grid gap-1">
                    Six-digit code
                    <input type="text" name="code" className="rounded border p-2" inputMode="numeric" autoComplete="one-time-code"
                      pattern="[0-9]{6}" maxLength={6} required autoFocus />
                  </label>
                  <button type="submit" className="rounded bg-blue-700 p-3 text-white" disabled={busy}>Verify and sign in</button>
                  <div className="flex flex-wrap gap-4">
                    <button type="button" className="text-blue-700 underline" disabled={busy} onClick={() => {
                      setPreviewCode("");
                      setError("");
                      setMessage("");
                    }}>Change email</button>
                    <button type="button" className="text-blue-700 underline" disabled={busy} onClick={requestPreviewCode}>Request a new code</button>
                  </div>
                </form>
              ) : (
                <form key="preview-email" className="grid gap-4" onSubmit={(event) => {
                  event.preventDefault();
                  requestPreviewCode();
                }}>
                  <p>Sample email: <strong>subscriber-preview@example.com</strong></p>
                  <label className="grid gap-1">
                    Email address
                    <input className="rounded border p-2" type="email" autoComplete="email" required
                      value={email} onChange={(event) => setEmail(event.currentTarget.value)} />
                  </label>
                  <button type="submit" className="rounded bg-blue-700 p-3 text-white" disabled={busy}>Continue</button>
                </form>
              )}
              <button type="button" className="text-blue-700 underline" disabled={busy} onClick={openDemoProfile}>Open separate Admin demo</button>
            </section>
          )}
          {!showDemoProfile && phase === "register" && (
            <form onSubmit={mode === "signin" ? signIn : register} className="grid gap-4">
              <label className="grid gap-1">
                Email address
                <input className="rounded border p-2" type="email" autoComplete="email" required
                  value={email} onChange={(event) => setEmail(event.currentTarget.value)} />
              </label>
              <label className="grid gap-1">
                {mode === "signin" ? "Password" : "Password (at least 12 characters)"}
                <input className="rounded border p-2" name="password" type="password"
                  autoComplete={mode === "signin" ? "current-password" : "new-password"} minLength={mode === "signup" ? 12 : undefined} required />
              </label>
              <button className="rounded bg-blue-700 p-3 text-white" disabled={busy}>{mode === "signin" ? "Sign in" : "Create account"}</button>
              <button className="rounded border p-3" type="button" disabled={busy}
                onClick={() => { setMode(mode === "signup" ? "signin" : "signup"); setError(""); }}>
                {mode === "signup" ? "Already have an account? Sign in" : "Create a new account"}
              </button>
              <button className="rounded border p-3" type="button" disabled={busy || !email.trim()}
                onClick={() => setPhase("verify")}>Continue an existing signup</button>
            </form>
          )}
          {!showDemoProfile && phase === "verify" && (
            <form onSubmit={verify} className="grid gap-4">
              <p>Verify your email address, {email}.</p>
              <label className="grid gap-1">
                Verification token
                <input className="rounded border p-2" name="token" autoComplete="off" required />
              </label>
              <button className="rounded bg-blue-700 p-3 text-white" disabled={busy}>Verify email</button>
              <button className="rounded border p-3" type="button" disabled={busy}
                onClick={() => void sendVerification()}>Resend verification</button>
              <button type="button" disabled={busy} onClick={() => setPhase("register")}>Use a different email</button>
            </form>
          )}
          {phase === "complete" &&
            <button className="rounded border p-3" type="button"
              onClick={() => { setMode("signin"); setPhase("register"); }}>Sign in</button>}
          {message && <p role="status" className="mt-4">{message}</p>}
          {error && <p role="alert" className="mt-4 text-red-800">{error}</p>}

        </>
      )}
    </div>
  );
}
