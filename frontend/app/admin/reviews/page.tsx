"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useAccountSession } from "../../components/AccountSession";
import { accountApiUrl } from "../../lib/accountApi";

type Review = { account_id: string; email: string; ends_at: string };
type Decision = "approved" | "denied";

export default function RegistrationReviews() {
  const { session } = useAccountSession();
  const token = session?.token;
  const [reviews, setReviews] = useState<Review[] | null>(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    setReviews(null);
    setFailure("");
    void (async () => {
      try {
        const url = accountApiUrl("/accounts/web/reviews");
        if (!url) throw new Error("Registration review is unavailable.");
        const response = await fetch(url, { headers: { Authorization: "Bearer " + token }, signal: controller.signal });
        if (response.status === 403) throw new Error("This BTA account is not authorized to review registrations.");
        if (!response.ok) throw new Error("Could not load registration requests. Try again.");
        const rows: Review[] = await response.json();
        if (!controller.signal.aborted) setReviews(rows);
      } catch (error) {
        if (!controller.signal.aborted) setFailure(error instanceof Error ? error.message : "Could not load requests.");
      }
    })();
    return () => controller.abort();
  }, [token, reload]);

  async function decide(event: FormEvent<HTMLFormElement>, accountId: string) {
    event.preventDefault();
    if (!token) return;
    const form = new FormData(event.currentTarget);
    const decision = form.get("decision") as Decision;
    const reason = String(form.get("reason") ?? "").trim();
    setNotice("");
    setFailure("");
    if (!reason) {
      setFailure("Enter a reason for the decision.");
      return;
    }
    setBusy(true);
    try {
      const url = accountApiUrl("/accounts/web/reviews");
      if (!url) throw new Error();
      const response = await fetch(url, {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({ account_id: accountId, decision, reason }),
      });
      if (response.status === 409) {
        setNotice("This request no longer needs a decision. The list has been refreshed.");
        setReload((count) => count + 1);
        return;
      }
      if (!response.ok) throw new Error();
      setReviews((rows) => rows?.filter((review) => review.account_id !== accountId) ?? []);
      setNotice(decision === "approved" ? "Approved. The reader’s email is queued." : "Denied. The reader’s email is queued.");
    } catch {
      setFailure("Could not save the decision. Check your session and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mx-auto max-w-xl space-y-4 px-4 py-8">
      <Link href="/" className="text-blue-800 underline">Home</Link>
      <h2 className="text-2xl font-bold">Web registration review</h2>
      {!session && <Link className="bta-button" href="/sign-in?return=review">Sign in</Link>}
      {session && (
        <>
          {notice && <p role="status">{notice}</p>}
          {failure && <p role="alert">{failure}</p>}
          {!reviews && !failure && <p role="status">Loading registration requests…</p>}
          {!reviews && failure && <button className="bta-button" onClick={() => setReload((count) => count + 1)}>Try again</button>}
          {reviews?.length === 0 && <p>No pending registration requests.</p>}
          {reviews?.map((review) => (
            <details key={review.account_id} className="border-b border-neutral-200 py-3">
              <summary className="min-h-11 cursor-pointer font-medium">{review.email}</summary>
              <p>Trial ends {new Date(review.ends_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })} (local time).</p>
              <form className="mt-3 grid gap-3" onSubmit={(event) => void decide(event, review.account_id)}>
                <label className="grid gap-1">Decision
                  <select name="decision" required defaultValue="" className="rounded border p-2">
                    <option value="" disabled>Select a decision</option>
                    <option value="approved">Approve</option>
                    <option value="denied">Deny</option>
                  </select>
                </label>
                <label className="grid gap-1">Internal reason
                  <textarea name="reason" required maxLength={1000} className="rounded border p-2" />
                </label>
                <button className="bta-button" type="submit" disabled={busy}>Save decision</button>
              </form>
            </details>
          ))}
        </>
      )}
    </section>
  );
}
