"use client";

import { accountApiUrl } from "../lib/accountApi";
import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { accountsEnabled, publicWebAccounts, useAccountSession } from "../components/AccountSession";
import WorkspaceHome from "../components/WorkspaceHome";

const storeLabels: Record<string, string> = {
  apple: "Apple App Store",
  google: "Google Play",
  microsoft: "Microsoft Store",
  web: "Web",
};

const showDemoProfile = !publicWebAccounts && process.env.NEXT_PUBLIC_BTA_LOCAL_PROFILE_PREVIEW === "1";

async function submitAccountAction(action: string, body: Record<string, string>) {
  const url = accountApiUrl(`/accounts/${action}`);
  if (!url) throw new Error("Account service unavailable");
  const response = await fetch(url, {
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
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("mode") === "signup") setMode("signup");
  }, []);
  const [email, setEmail] = useState("");
  const [phase, setPhase] = useState<"register" | "verify" | "complete">("register");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewCode, setPreviewCode] = useState("");
  const [codeRequested, setCodeRequested] = useState(false);
  const [rememberSession, setRememberSession] = useState(false);

  async function finishSignIn(token: string, newAccount = false) {
    const response = await fetch(accountApiUrl(`/accounts/me`)!, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) throw new Error("Couldn't load account.");
    const account = await response.json();
    setSession({ token, accountId: account.id, email: account.email, signupStore: storeLabels[account.signup_store] ?? "Unknown" });
    const returnTo = new URLSearchParams(window.location.search).get("return");
    if (newAccount) router.push("/stay-connected?setup=profile");
    else if (publicWebAccounts && returnTo === "review") router.push("/admin/reviews");
    else router.push(publicWebAccounts || returnTo === "search" ? "/" : "/stay-connected");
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
      const response = await fetch(accountApiUrl(`/accounts/login`)!, {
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
        accountApiUrl(`/accounts/local-demo-session`)!, { method: "POST" },
      );
      if (!response.ok) throw new Error();
      const token = (await response.json()).access_token as string;
      await finishSignIn(token);
    }, "We couldn't open the local demo profile. Please try again.");
  }

  function requestPreviewCode() {
    void run(async () => {
      const response = await fetch(accountApiUrl(publicWebAccounts ? "/accounts/web/request-code" : "/accounts/local-subscriber-code")!, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(publicWebAccounts ? { email, mode } : { email }),
      });
      if (response.status === 429) {
        setError("Wait 15 seconds before requesting another code.");
        return;
      }
      if (!response.ok) throw new Error();
      if (publicWebAccounts) setMessage("If this address is eligible, BTA will email a code.");
      else setPreviewCode((await response.json()).preview_code);
      setCodeRequested(true);
    }, publicWebAccounts ? "We could not request a code. Try again shortly." : "Use the sample email and try again.");
  }

  function verifyPreviewCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = new FormData(event.currentTarget).get("code");
    void run(async () => {
      const response = await fetch(accountApiUrl(publicWebAccounts ? "/accounts/web/verify-code" : "/accounts/local-subscriber-verify")!, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: publicWebAccounts ? "include" : "same-origin",
        body: JSON.stringify(publicWebAccounts ? { email, mode, code, remember_session: rememberSession } : { email, code }),
      });
      const codeErrors: Record<number, string> = {
        400: "That code did not match. Check the six digits and try again.",
        409: "This code is no longer valid. Request a new code.",
        410: "This code has expired. Request a new code.",
        429: "Too many attempts. Request a new code.",
      };
      if (codeErrors[response.status]) {
        setError(codeErrors[response.status]);
        return;
      }
      if (!response.ok) throw new Error();
      const { access_token, new_account } = await response.json();
      await finishSignIn(access_token, new_account === true);
    }, "We could not verify your code. Please try again.");
  }

  if (!accountsEnabled) return <p>Sign-in is unavailable.</p>;

  return (
    <div className="mx-auto max-w-xl px-4 py-8">
      <WorkspaceHome />
      <h2 className="mb-5 text-3xl font-bold">{mode === "signup" ? "Sign up" : "Sign in"}</h2>
      {session ? <p>You are signed in as {session.email}.</p> : (
        <>
          {(showDemoProfile || publicWebAccounts) && (
            <section className="space-y-4" aria-labelledby="email-code-preview">
              <h3 id="email-code-preview" className="font-semibold">{publicWebAccounts && mode === "signup" ? "Sign up with an email code" : "Sign in with an email code"}</h3>
              {showDemoProfile && <p className="text-sm text-neutral-700">Local preview. Use the sample email and code shown below. This preview sends no emails.</p>}
              {codeRequested ? (
                <form key={previewCode || email} className="grid gap-4" onSubmit={verifyPreviewCode}>
                  {showDemoProfile ? <p>For this preview, enter <strong>{previewCode}</strong>.</p> : <p>Enter the six-digit code from your inbox. It expires in 10 minutes.</p>}
                  <label className="grid gap-1">
                    Six-digit code
                    <input type="text" name="code" className="rounded border p-2" inputMode="numeric" autoComplete="one-time-code"
                      pattern="[0-9]{6}" maxLength={6} required autoFocus />
                  </label>
                  {publicWebAccounts && (
                    <label className="flex min-h-11 items-center gap-2">
                      <input type="checkbox" checked={rememberSession} onChange={(event) => setRememberSession(event.target.checked)} />
                      Stay signed in on this device
                    </label>
                  )}
                  <button type="submit" className="rounded bg-blue-700 p-3 text-white" disabled={busy}>Verify and sign in</button>
                  <div className="flex flex-wrap gap-4">
                    <button type="button" className="text-blue-700 underline" disabled={busy} onClick={() => {
                      setPreviewCode("");
                      setCodeRequested(false);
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
                  {showDemoProfile && <p>Sample email: <strong>subscriber-preview@example.com</strong></p>}
                  <label className="grid gap-1">
                    Email address
                    <input className="rounded border p-2" type="email" autoComplete="email" required
                      value={email} onChange={(event) => setEmail(event.currentTarget.value)} />
                  </label>
                  <button type="submit" className="rounded bg-blue-700 p-3 text-white" disabled={busy}>Continue</button>
                </form>
              )}
              {publicWebAccounts && (
                <p className="text-sm text-neutral-700">
                  {mode === "signin" ? "New to BTA? " : "Already have a BTA account? "}
                  <button type="button" className="text-blue-700 underline" disabled={busy} onClick={() => {
                    setMode(mode === "signin" ? "signup" : "signin");
                    setCodeRequested(false);
                    setError("");
                    setMessage("");
                  }}>
                    {mode === "signin" ? "Sign up" : "Sign in"}
                  </button>
                </p>
              )}
              {showDemoProfile && <button type="button" className="text-blue-700 underline" disabled={busy} onClick={openDemoProfile}>Open separate Admin demo</button>}
            </section>
          )}
          {!publicWebAccounts && !showDemoProfile && phase === "register" && (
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
          {!publicWebAccounts && !showDemoProfile && phase === "verify" && (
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
