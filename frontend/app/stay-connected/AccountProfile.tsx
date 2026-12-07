"use client";

import PrivacyNotice from "../components/PrivacyNotice";
import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import styles from "./accordion.module.css";
import type { AudienceFormData } from "../components/audience/AudiencePrompt";

function ProfileSummary({ children, highlighted = false }: { children: ReactNode; highlighted?: boolean }) {
  return (
    <summary className={highlighted ? `${styles.summary} ${styles.sectionTitle}` : styles.summary}>
      <span>{children}</span><span className={styles.arrow} aria-hidden="true">⌄</span>
    </summary>
  );
}

function SettingsSection({ title, open, toggle, hint, children }: {
  title: string;
  open: boolean;
  toggle: () => void;
  hint: string;
  children: ReactNode;
}) {
  const [helpOpen, setHelpOpen] = useState(false);
  const id = useId();
  return (
    <div className="py-2">
      <div className={styles.settingsHeader}>
        <button type="button" className={styles.settingsToggle} aria-expanded={open}
          aria-controls={`${id}-content`} onClick={toggle}>
          {title}
          <span className={styles.settingsArrow} aria-hidden="true">{open ? "⌃" : "⌄"}</span>
        </button>
        <button type="button" className={styles.helpButton} aria-label={`Help with ${title}`}
          aria-expanded={helpOpen} aria-controls={`${id}-help`}
          onClick={() => setHelpOpen((value) => !value)}>
          <span aria-hidden="true">ⓘ</span>
        </button>
      </div>
      <div id={`${id}-help`} hidden={!helpOpen} className="mb-2 rounded bg-blue-50 p-3 text-sm text-neutral-800">
        <p>{hint}</p>
        <div className="mt-2 flex flex-wrap gap-4">
          <Link href="/menu/faqs" className="text-blue-800 underline">FAQs</Link>
          <Link href="/menu/ai-guide#chatbot" className="text-blue-800 underline">AI Guide and chatbot preview</Link>
        </div>
      </div>
      <div id={`${id}-content`} hidden={!open}>{children}</div>
    </div>
  );
}

type Profile = Partial<AudienceFormData>;
export type ProfileSettings = {
  onboarding_complete: boolean;
  language: "default" | "en" | "es";
  ai_mode: "builtin" | "own";
  question_history: "none" | "device";
  result_download: "downloads" | "prompt";
};

const fields = [
  ["firstName", "First name", "given-name"],
  ["lastName", "Last name", "family-name"],
  ["organization", "Organization", "organization"],
  ["city", "City", "address-level2"],
  ["state", "State", "address-level1"],
] as const;

const contactTypes = [
  "Individual", "Church", "Faith-Based Organization", "Ministry",
  "Business", "Non-Profit", "Educational Institution", "Other",
];

function TesterAccessPreview({ button }: { button: string }) {
  const [crmContactCreated, setCrmContactCreated] = useState(false);
  const [testerApproved, setTesterApproved] = useState(false);

  return (
    <section className="mt-4 space-y-2" aria-labelledby="tester-access-preview">
      <h4 id="tester-access-preview" className="font-semibold">Tester access</h4>
      <p>Tester requests go to <a className="text-blue-700 underline" href="mailto:info@bibleta.com">info@bibleta.com</a>.</p>
      <p>Find or create the contact in HubSpot before approving tester access. The tester must verify the same email in BTA to use the restricted download without store checkout.</p>
      <p>Sample contact: tester-preview@example.com. These controls simulate CRM and access changes.</p>
      <p role="status">CRM contact: {crmContactCreated ? "Confirmed" : "Not yet confirmed"}. Tester access: {testerApproved ? "Approved" : "Not approved"}.</p>
      <div className="flex flex-wrap gap-2">
        {!crmContactCreated && <button type="button" className={button} onClick={() => setCrmContactCreated(true)}>Simulate CRM contact confirmation</button>}
        <button type="button" className={button} disabled={!crmContactCreated} onClick={() => setTesterApproved(!testerApproved)}>
          {testerApproved ? "Revoke sample tester access" : "Approve sample tester access"}
        </button>
      </div>
    </section>
  );
}

const supportSubscribers = [
  { name: "Jamie Preview", email: "jamie-preview@example.com", accountId: "BTA-DEMO-1001", crmId: "CRM-DEMO-201", store: "Apple App Store", situation: "second-device", profileSaved: false, storageSaved: false, ownAiConnected: false },
  { name: "Morgan Preview", email: "morgan-preview@example.com", accountId: "BTA-DEMO-1002", crmId: "CRM-DEMO-202", store: "Google Play", situation: "pending", profileSaved: true, storageSaved: true, ownAiConnected: false },
] as const;

const HOUR_MS = 60 * 60 * 1000;
const TRIAL_REMINDER_HOURS = 48;

function TrialCountdown({ endsAt }: { endsAt: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const remaining = endsAt - now;
  const hours = Math.ceil(remaining / HOUR_MS);
  const days = Math.floor(hours / 24);
  const extraHours = hours % 24;
  const timeLeft = remaining <= 0
    ? "Trial ended. Check the billing store for your subscription status."
    : days > 0
      ? days + (days === 1 ? " day" : " days") + (extraHours ? " and " + extraHours + (extraHours === 1 ? " hour" : " hours") : "") + " left in your trial."
      : hours === 1 ? "Less than one hour left in your trial." : hours + " hours left in your trial.";

  return (
    <div className="space-y-2 rounded bg-blue-50 p-3">
      <p className="font-medium">{timeLeft}</p>
      <p>Trial end (sample) · <time dateTime={new Date(endsAt).toISOString()}>{new Date(endsAt).toLocaleString()}</time></p>
      {remaining > 0 && remaining <= TRIAL_REMINDER_HOURS * HOUR_MS && (
        <p>Your trial ends within 48 hours. To avoid renewal, check the cancellation deadline in Apple Subscriptions.</p>
      )}
    </div>
  );
}

function SubscriptionPreview({ input, button, row }: { input: string; button: string; row: string }) {
  const [scenario, setScenario] = useState("setup");
  const [trialEndsAt, setTrialEndsAt] = useState<number | null>(null);
  const [subscriber, setSubscriber] = useState<(typeof supportSubscribers)[number] | null>(null);
  const [lookupTried, setLookupTried] = useState(false);
  const [lookup, setLookup] = useState("");
  const [status, setStatus] = useState("");
  const verified = ["trial-start", "trial", "active", "second-device"].includes(scenario);
  const pending = scenario === "pending";
  function findSubscriber(value: string) {
    const query = value.trim().toLowerCase();
    const match = supportSubscribers.find((entry) =>
      [entry.accountId, entry.crmId, entry.email].some((identifier) => identifier.toLowerCase() === query));
    setSubscriber(match ?? null);
    setLookupTried(true);
    setScenario(match?.situation ?? "setup");
    setStatus("");
  }

  return (
    <>
      <details className={row}>
        <ProfileSummary>Subscriber Situation</ProfileSummary>
        <form className="mt-3 space-y-2" onSubmit={(event) => {
          event.preventDefault();
          findSubscriber(lookup);
        }}>
          <label className="block">BTA Account ID, CRM record ID, or email
            <input className={input} name="subscriber" type="search" required value={lookup} onChange={(event) => setLookup(event.currentTarget.value)} />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-neutral-600">Try a sample account</span>
            {supportSubscribers.map((entry) => (
              <button key={entry.accountId} type="button" className="bta-button" onClick={() => {
                setLookup(entry.accountId);
                findSubscriber(entry.accountId);
              }}>{entry.accountId}</button>
            ))}
          </div>
          <button type="submit" className={button}>Find subscriber</button>
        </form>
        {subscriber ? (
          <section className="my-3 space-y-2" aria-label="Selected subscriber">
            <p role="status"><strong>Viewing {subscriber.name}</strong></p>
            <dl className="space-y-1">
              <div><dt className="inline font-medium">Email </dt><dd className="inline">{subscriber.email}</dd></div>
              <div><dt className="inline font-medium">BTA Account ID </dt><dd className="inline">{subscriber.accountId}</dd></div>
              <div><dt className="inline font-medium">CRM record ID </dt><dd className="inline">{subscriber.crmId}</dd></div>
              <div><dt className="inline font-medium">Signup store </dt><dd className="inline">{subscriber.store}</dd></div>
            </dl>
            <details key={subscriber.accountId} className={row}>
              <ProfileSummary>Save results troubleshooting</ProfileSummary>
              <details className={row}>
                <ProfileSummary>User Profile = {subscriber.profileSaved ? "Saved" : "Needs confirmation"}</ProfileSummary>
                <dl className="mt-2 space-y-1">
                  <div><dt className="inline font-medium">Name = </dt><dd className="inline">{subscriber.profileSaved ? subscriber.name : "Not provided"}</dd></div>
                  <div><dt className="inline font-medium">Verified email = </dt><dd className="inline">{subscriber.email}</dd></div>
                  <div><dt className="inline font-medium">Contact type = </dt><dd className="inline">{subscriber.profileSaved ? "Individual" : "Not provided"}</dd></div>
                  <div><dt className="inline font-medium">Organization = </dt><dd className="inline">Not provided</dd></div>
                  <div><dt className="inline font-medium">City and state = </dt><dd className="inline">Not provided</dd></div>
                  <div><dt className="inline font-medium">Email updates = </dt><dd className="inline">Off</dd></div>
                </dl>
                <p className="mt-2"><strong>What to tell the reader.</strong> Without access to your verified email inbox, you cannot receive a sign-in code. {subscriber.profileSaved ? "Your profile is saved." : "To enable saving, review User Profile and select Save profile."}</p>
              </details>
              <details className={row}>
                <ProfileSummary>System Settings = {subscriber.storageSaved ? "Saved" : "Using defaults"}</ProfileSummary>
                <dl className="mt-2 space-y-1">
                  <div><dt className="inline font-medium">AI preference = </dt><dd className="inline">{subscriber.ownAiConnected ? "Reader’s own AI" : "BTA’s built-in AI"}</dd></div>
                  <div><dt className="inline font-medium">Language = </dt><dd className="inline">Default</dd></div>
                  <div><dt className="inline font-medium">Voice = </dt><dd className="inline">Default</dd></div>
                </dl>
                <p className="mt-2"><strong>What to tell the reader.</strong> You can ask Scripture questions with the defaults. To change your AI, language, voice, or storage preferences, open System Settings and save your changes.</p>
              </details>
              <details className={row}>
                <ProfileSummary>Storage and downloads = {subscriber.storageSaved ? "Saved" : "Needs setup"}</ProfileSummary>
                <dl className="mt-2 space-y-1">
                  <div><dt className="inline font-medium">Question history = </dt><dd className="inline">{subscriber.storageSaved ? "On this device" : "Off"}</dd></div>
                  <div><dt className="inline font-medium">Result download location = </dt><dd className="inline">{subscriber.storageSaved ? "Choose a location when downloading" : "Not configured"}</dd></div>
                </dl>
                <p className="mt-2"><strong>What to tell the reader.</strong> {subscriber.storageSaved ? "Your download preference is saved. Choose a location when you download an eligible result." : "Saving results is unavailable until you choose a download location preference in Storage and downloads and select Save settings."}</p>
              </details>
              <details className={row}>
                <ProfileSummary>Reader’s own AI = {subscriber.ownAiConnected ? "Connected" : "Not connected"}</ProfileSummary>
                <p className="mt-2">{subscriber.ownAiConnected ? "A provider connection is active." : "No personal AI provider connection is active."}</p>
                <p className="mt-2"><strong>What to tell the reader.</strong> {subscriber.ownAiConnected ? "Your own AI is connected." : "You can still ask questions with the built-in AI. To save eligible results to an outside location, select Use my own AI under AI preference and connect your provider."}</p>
              </details>
              <p className="mt-2 text-sm text-neutral-600">These are sample setup checks. Downloads are unavailable in this preview.</p>
            </details>
          </section>
        ) : lookupTried && <p role="status">No sample subscriber found.</p>}
        <p className="text-sm text-neutral-600">Admin preview with sample purchases. Use the selector to see what support would show in each situation.</p>
        <label className="block">
          Sample support situation
          <select className={input} value={scenario} onChange={(event) => {
            const next = event.currentTarget.value;
            setScenario(next);
            setTrialEndsAt(next === "trial-start" || next === "trial"
              ? Date.now() + (next === "trial-start" ? 168 : TRIAL_REMINDER_HOURS) * HOUR_MS : null);
            setStatus("");
          }}>
            <option value="setup">New subscriber</option>
            <option value="trial-start">Seven-day trial just started</option>
            <option value="trial">Trial ending in 48 hours</option>
            <option value="active">Active Apple subscription</option>
            <option value="second-device">Apple subscriber on a Google Play device</option>
            <option value="restore">Reinstalled with access missing</option>
            <option value="pending">Waiting for store confirmation</option>
          </select>
        </label>
        <TesterAccessPreview button={button} />
      </details>
      <details className={row}>
        <ProfileSummary>Store subscription status</ProfileSummary>
        {subscriber && <p className="mt-2">Viewing billing example for {subscriber.name}.</p>}
        <div className="space-y-3 pt-2">
          {scenario === "setup" && <>
            <p>One BTA plan includes Scripture exploration, built-in AI, and the option to connect your own AI.</p>
            <p>The reader chooses monthly or yearly in the app store. After they open BTA, BTA checks for a confirmed purchase or trial.</p>
            <button type="button" className={button} onClick={() => setStatus("In the live flow, BTA would verify the purchase or trial with the store before setting up subscriber access.")}>Preview purchase check</button>
          </>}
          {verified && <>
            <p className="font-medium">Billed through Apple App Store</p>
            <p>{trialEndsAt !== null && scenario.startsWith("trial") ? "Free trial · Monthly" : "Active · Monthly"}</p>
            {!scenario.startsWith("trial") && <p>Next renewal (sample) · December 2, 2026. See the billing store for the amount.</p>}
            <p>Pending change · None</p>
            {scenario.startsWith("trial") && trialEndsAt !== null && <TrialCountdown key={trialEndsAt} endsAt={trialEndsAt} />}
            {scenario === "second-device" && <p>Your Apple subscription already gives this BTA account access. You don’t need to buy it again on Google Play.</p>}
            <button type="button" className={button} onClick={() => setStatus("In the live flow, billing changes would open Apple Subscriptions.")}>Manage through Apple</button>
          </>}
          {scenario === "restore" && <>
            <p>Use the same BTA account and the store account you originally paid with.</p>
            <button type="button" className={button} onClick={() => {
              setScenario("pending");
              setStatus("Restore requested for the sample purchase.");
            }}>Restore purchase</button>
          </>}
          {pending && <>
            <p>We’re still checking your purchase. Wait for confirmation before trying another purchase.</p>
            <button type="button" className={button} onClick={() => {
              setScenario("active");
              setStatus("Sample purchase verified. BTA access restored.");
            }}>Check again</button>
          </>}
          {status && <p role="status">{status}</p>}
        </div>
      </details>
    </>
  );
}
export default function AccountProfile({
  initial, accountId, signupStore, saveProfile, initialSettings, saveSettings, skipSetup, startWithProfile = false,
}: {
  initial: Profile;
  accountId: string;
  signupStore: string;
  saveProfile: (profile: Profile) => Promise<void>;
  initialSettings: ProfileSettings;
  startWithProfile?: boolean;
  saveSettings: (settings: ProfileSettings, finishOnboarding: boolean) => Promise<void>;
  skipSetup: (settings: ProfileSettings) => Promise<void>;
}) {
  const [profile, setProfile] = useState(initial);
  const [settings, setSettings] = useState(initialSettings);
  const [showOnboarding, setShowOnboarding] = useState(!initialSettings.onboarding_complete);
  const [profileConfirmed, setProfileConfirmed] = useState(false);
  const [confirmedSettings, setConfirmedSettings] = useState<ProfileSettings | null>(null);
  const onboardingHeading = useRef<HTMLHeadingElement>(null);
  const profileSection = useRef<HTMLDetailsElement>(null);
  const settingsSection = useRef<HTMLDetailsElement>(null);
  const [skipError, setSkipError] = useState(false);
  const [showSettingsJump, setShowSettingsJump] = useState(false);
  useEffect(() => {
    if (initialSettings.onboarding_complete) return;
    onboardingHeading.current?.focus();
    if (startWithProfile && profileSection.current) profileSection.current.open = true;
  }, [initialSettings.onboarding_complete, startWithProfile]);
  const [openSetting, setOpenSetting] = useState("");
  function toggleSetting(title: string) {
    setOpenSetting((current) => current === title ? "" : title);
  }
  const ai = settings.ai_mode;

  function updateSetting<K extends keyof ProfileSettings>(key: K, value: ProfileSettings[K]) {
    setSettings((current) => ({ ...current, [key]: value }));
  }
  const [status, setStatus] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const [settingsStatus, setSettingsStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [demoConnection, setDemoConnection] = useState(false);
  const [connectionMessage, setConnectionMessage] = useState("");

  function testDemoConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const isFixture = new FormData(form).get("demo-key") === "bta-demo";
    form.reset();
    setDemoConnection(isFixture);
    setConnectionMessage(isFixture
      ? "Demo connection verified. No request was sent to an AI provider."
      : "Enter the demo value shown here. Do not enter a real API key.");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      await saveProfile(profile);
      if (showOnboarding && confirmedSettings) {
        await saveSettings(confirmedSettings, true);
        setShowOnboarding(false);
        setSettingsStatus("");
        setStatus("Account profile saved.");
      } else if (showOnboarding) {
        setProfileConfirmed(true);
        setStatus("Account profile saved.");
      } else {
        setStatus("Account profile saved.");
      }
    } catch {
      setStatus("We couldn't save your profile. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function updateSettings(keepDefaults = false) {
    setSettingsBusy(true);
    setSettingsStatus("");
    try {
      const chosen = keepDefaults ? initialSettings : settings;
      await saveSettings(chosen, showOnboarding && profileConfirmed);
      if (keepDefaults) setSettings(chosen);
      const confirmation = keepDefaults ? "Default settings kept." : "System settings saved.";
      if (!showOnboarding) {
        setSettingsStatus(confirmation);
      } else if (profileConfirmed) {
        setShowOnboarding(false);
        setStatus("");
        setSettingsStatus(confirmation);
      } else {
        setConfirmedSettings(chosen);
        setSettingsStatus(confirmation);
      }
    } catch {
      setSettingsStatus("We couldn't save your settings. Please try again.");
    } finally {
      setSettingsBusy(false);
    }
  }

  async function skipOnboarding() {
    setSettingsBusy(true);
    setSkipError(false);
    try {
      await skipSetup(confirmedSettings ?? initialSettings);
    } catch {
      setSkipError(true);
    } finally {
      setSettingsBusy(false);
    }
  }

  function update<K extends keyof Profile>(key: K, value: Profile[K]) {
    setProfile((current) => ({ ...current, [key]: value }));
  }

  const input = "mt-2 w-full rounded border border-neutral-300 p-3";
  const row = "py-2";
  const button = "rounded bg-blue-700 px-4 py-3 text-white disabled:opacity-60";

  return (
    <div className="space-y-5">
      {showOnboarding && (
        <section className="space-y-3 rounded bg-blue-50 p-4" aria-labelledby="account-setup-heading">
          <h3 id="account-setup-heading" ref={onboardingHeading} tabIndex={-1} className="text-lg font-semibold">
            Set up your BTA account
          </h3>
          {startWithProfile && <p>Start by adding your first and last name in User Profile. Your verified email is already filled in.</p>}
          <p><strong>Use BTA right away.</strong> You can ask Scripture questions and read answers using BTA’s built-in AI, default language, and default voice.</p>
          <p><strong>What needs setup.</strong> To connect your own AI, save question history on this device, or choose where eligible downloads go, review System Settings. BTA starts with question history off. Saving results to an outside location requires your own AI.</p>
          <p>You can skip now and return to Your BTA Account anytime to review your profile or change settings.</p>
          <aside className="rounded bg-white p-3" aria-label="Privacy Notice">
            <PrivacyNotice />
          </aside>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="bta-button" disabled={busy || settingsBusy} onClick={() => {
              const section = profileSection.current;
              if (!section) return;
              section.open = true;
              if (settingsSection.current) settingsSection.current.open = true;
              setShowSettingsJump(true);
            }}>Review profile and settings</button>
            <button type="button" className="bta-button" disabled={busy || settingsBusy}
              onClick={() => void skipOnboarding()}>Skip for now</button>
          </div>
          {showSettingsJump && (
            <button type="button" className="bta-button" onClick={() => {
              const section = settingsSection.current;
              if (!section) return;
              section.open = true;
              section.querySelector("summary")?.focus();
              section.scrollIntoView({ block: "start" });
            }}>Go to System Settings</button>
          )}
          {skipError && <p role="alert">We couldn’t skip setup. Please try again.</p>}
        </section>
      )}
      <details ref={profileSection} className={row}>
        <ProfileSummary highlighted>User Profile</ProfileSummary>
        <form onSubmit={submit} className="space-y-1">
          {fields.slice(0, 2).map(([key, label, autocomplete]) => (
            <details key={key} className={row}>
              <ProfileSummary>{label} · {profile[key] || "Add information"}</ProfileSummary>
              <label className="mt-2 block">{label}
                <input className={input} autoComplete={autocomplete} value={profile[key] ?? ""}
                  onChange={(event) => update(key, event.currentTarget.value)} />
              </label>
            </details>
          ))}
          <details className={row}>
            <ProfileSummary>Email address · {profile.email}</ProfileSummary>
            <p className="mt-2">This is your verified sign-in email. Manage sign-in details in Account Management.</p>
          </details>
          <details className={row}>
            <ProfileSummary>Contact type · {profile.contactType || "Add information"}</ProfileSummary>
            <label className="mt-2 block">Contact type
              <select className={input} value={profile.contactType ?? ""}
                onChange={(event) => update("contactType", event.currentTarget.value as Profile["contactType"])}>
                <option value="">Select contact type</option>
                {contactTypes.map((type) => <option key={type}>{type}</option>)}
              </select>
            </label>
          </details>
          {fields.slice(2).map(([key, label, autocomplete]) => (
            <details key={key} className={row}>
              <ProfileSummary>{label} · {profile[key] || "Add information"}</ProfileSummary>
              <label className="mt-2 block">{label}
                <input className={input} autoComplete={autocomplete} value={profile[key] ?? ""}
                  onChange={(event) => update(key, event.currentTarget.value)} />
              </label>
            </details>
          ))}
          <details className={row}>
            <ProfileSummary>App store · {signupStore}</ProfileSummary>
            <p className="mt-2">This is the store where you originally signed up. The store that bills you can be different.</p>

          </details>
          <details className={row}>
            <ProfileSummary>Email updates · {profile.consent ? "On" : "Off"}</ProfileSummary>
            <label className="mt-2 flex items-start gap-3">
              <input className="mt-1" type="checkbox" checked={profile.consent ?? false}
                onChange={(event) => update("consent", event.currentTarget.checked)} />
              Send me occasional updates from Bible Therapy Assistant™ and TAD Concepts.
            </label>
          </details>
          <div className="py-3">
            <label htmlFor="bta-account-id" className="font-medium">BTA Account ID</label>
            <div className="mt-2 flex flex-wrap gap-2">
              <input className="min-w-0 flex-1 rounded border border-neutral-300 p-2" id="bta-account-id"
                value={accountId} readOnly aria-describedby="bta-account-help" />
              <button type="button" className="rounded bg-neutral-100 px-4 py-2 text-blue-800"
                aria-label="Copy BTA Account ID" onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(accountId);
                    setCopyStatus("Account ID copied.");
                  } catch {
                    setCopyStatus("Select the Account ID to copy it.");
                  }
                }}>Copy</button>
            </div>
            <p id="bta-account-help" className="mt-1 text-sm text-neutral-700">
              Share this ID with BTA Support if you need help.
            </p>
            <p role="status" className="text-sm">{copyStatus}</p>
          </div>
          <div className="pt-4">
            <button className={button} disabled={busy || settingsBusy}>{busy ? "Saving…" : "Save profile"}</button>
            <p role="status" className="mt-2">{status}</p>
          </div>
        </form>
      </details>
      <details ref={settingsSection} className={row}>
        <ProfileSummary highlighted>System Settings</ProfileSummary>
        {showOnboarding && (
          <section className="my-4 space-y-3 rounded bg-blue-50 p-4" aria-labelledby="first-sign-in-settings">
            <h4 id="first-sign-in-settings" className="text-lg font-semibold">
              Review your settings
            </h4>
            <p>BTA starts with its built-in default AI, default language and voice, and no saved question history.</p>
            <p>Open any section below to make changes, or keep the defaults. You can come back and change your settings anytime.</p>
            <button type="button" className="rounded bg-white px-4 py-3 text-blue-800"
              disabled={settingsBusy || busy} onClick={() => void updateSettings(true)}>Keep defaults</button>
          </section>
        )}
        <SettingsSection title="AI preference" open={openSetting === "AI preference"} toggle={() => toggleSetting("AI preference")}
          hint="To use your own AI, choose Use my own AI and open AI connection. The preview uses a demo key. When live connections are available, BTA will tell you what to get from your provider.">
          <fieldset className="mt-3 space-y-2">
            <legend className="sr-only">AI preference</legend>
            <label className="flex gap-2"><input type="radio" name="ai-mode" checked={ai === "builtin"}
              onChange={() => updateSetting("ai_mode", "builtin")} />Use BTA’s built-in ChatGPT</label>
            <label className="flex gap-2"><input type="radio" name="ai-mode" checked={ai === "own"}
              onChange={() => updateSetting("ai_mode", "own")} />Use my own AI</label>
          </fieldset>
          <p className="my-3">{ai === "own"
            ? "When provider connections are available, you can connect your AI and choose an outside save location."
            : "Results generated with built-in ChatGPT have no outside save option."}</p>
          {ai === "own" && (
            <details className="my-4" open>
              <ProfileSummary>AI connection</ProfileSummary>
              <form onSubmit={testDemoConnection} className="mt-3 space-y-3" autoComplete="off">
                <label className="block">AI provider
                  <select className={input} aria-label="AI provider" defaultValue="demo">
                    <option value="demo">Demo provider</option>
                  </select>
                </label>
                <p className="text-sm text-neutral-600">
                  Local preview only. Use <code>bta-demo</code> to try this form. Do not enter a real key.
                </p>
                <label className="block">API key
                  <input className={input} name="demo-key" type="password" autoComplete="off" required />
                </label>
                <button type="submit" className={button}>{demoConnection ? "Test again" : "Test connection"}</button>
                {demoConnection && (
                  <button type="button" className="ml-3 rounded border px-4 py-3" onClick={() => {
                    setDemoConnection(false);
                    setConnectionMessage("Demo connection removed.");
                  }}>Disconnect demo</button>
                )}
                <p role="status">{connectionMessage}</p>
              </form>
            </details>
          )}
        </SettingsSection>
        <SettingsSection title="Language preference" open={openSetting === "Language preference"} toggle={() => toggleSetting("Language preference")}
          hint="Choose your preferred language, then select Save settings. For now, BTA remembers your choice. The preview still displays the app and results in their usual language.">
          <label className="mt-3 block" htmlFor="preferred-language">Preferred language</label>
          <select id="preferred-language" className={input} value={settings.language}
            onChange={(event) => updateSetting("language", event.currentTarget.value as ProfileSettings["language"])}>
            <option value="default">BTA default</option>
            <option value="en">English</option>
            <option value="es">Español (Spanish)</option>
          </select>
          <p className="my-3 text-sm text-neutral-600">The preview saves your preference. It does not change the language of the app or its results yet.</p>
        </SettingsSection>
        <SettingsSection title="Voice selection" open={openSetting === "Voice selection"} toggle={() => toggleSetting("Voice selection")}
          hint="Use the microphone test to see and hear what BTA understood. Use the read-aloud sample to hear the selected voice. These tests will be available when voice selection is enabled.">
          <fieldset disabled className="my-4 space-y-3" aria-describedby="voice-selection-note">
            <legend className="sr-only">Voice selection</legend>
            <p id="voice-selection-note" className="text-sm text-neutral-600">
              Voice selection is coming later. You can still dictate and listen to results.
            </p>
            <label className="block">Speech input (speech-to-text)
              <select className={input}><option>Device default</option></select>
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="button" className={button}>Test microphone</button>
              <button type="button" className={button}>Read back what BTA heard</button>
            </div>
            <label className="block">Read-aloud voice (text-to-speech)
              <select className={input}><option>Device default</option></select>
            </label>
            <button type="button" className={button}>Play voice sample</button>
          </fieldset>
        </SettingsSection>
        <SettingsSection title="Storage and downloads" open={openSetting === "Storage and downloads"} toggle={() => toggleSetting("Storage and downloads")}
          hint="Choose whether to keep your question history. On this device means it stays on the device you’re using. If you use your own AI, you can also choose where to download results when downloads are available.">
          <fieldset className="my-4 space-y-3 pt-3">
            <legend className="sr-only">Storage and downloads</legend>
            <label className="block font-medium" htmlFor="question-history">Question history</label>
            <select id="question-history" className={input} value={settings.question_history}
              onChange={(event) => updateSetting("question_history", event.target.value === "device" ? "device" : "none")}>
              <option value="none">Don’t save history</option>
              <option value="device">On this device</option>
              <option disabled>Cloud storage — not yet available</option>
            </select>
            {ai === "own" && (
              <>
                <label className="block font-medium" htmlFor="result-download">Result download location</label>
                <select id="result-download" className={input} value={settings.result_download}
                  onChange={(event) => updateSetting("result_download", event.target.value === "prompt" ? "prompt" : "downloads")}>
                  <option value="downloads">Use this device’s Downloads folder</option>
                  <option value="prompt">Choose a location when downloading</option>
                </select>
                <p className="text-sm text-neutral-600">The available locations depend on your device.</p>
              </>
            )}
            <p>When downloads are available, eligible results will download as PDF files (.pdf).</p>
            <p className="text-sm text-neutral-600">Preview: these settings save your preferences. History and result downloads are not active here.</p>
          </fieldset>
        </SettingsSection>
        <button type="button" className={button} disabled={settingsBusy || busy} onClick={() => void updateSettings()}>
          {settingsBusy ? "Saving…" : "Save settings"}
        </button>
        <p role="status" className="mt-2">{settingsStatus}</p>
      </details>
      {process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS === "1" && initial.email === "profile-demo@example.com" && (
        <details className={row}>
          <ProfileSummary highlighted>Admin</ProfileSummary>
          <details className={row}>
            <ProfileSummary>Administrator Profile</ProfileSummary>
            <p className="mt-2 text-sm text-neutral-600">Local preview of the administrator’s account.</p>
            <dl className="mt-3 space-y-3">
              <div>
                <dt className="font-medium">Admin user ID</dt>
                <dd>DonB</dd>
              </div>
              <div>
                <dt className="font-medium">BTA role</dt>
                <dd>Administrator</dd>
              </div>
              <div>
                <dt className="font-medium">HubSpot staff account</dt>
                <dd>Required. Staff account linking is pending.</dd>
              </div>
              <div>
                <dt className="font-medium">Sign-in method</dt>
                <dd>Passkey. Enrollment is pending.</dd>
              </div>
            </dl>
          </details>
          <details className={row}>
            <ProfileSummary>Troubleshooting Guide</ProfileSummary>
            <dl className="mt-2 space-y-2">
              <div><dt className="font-medium">Signup store</dt><dd>Where the reader first signed up. See App store in User Profile.</dd></div>
              <div><dt className="font-medium">Billing store</dt><dd>The store that confirmed the purchase and manages charges and changes.</dd></div>
              <div><dt className="font-medium">Status and billing period</dt><dd>Whether access is in trial, active, or still being checked, and whether renewal is monthly or yearly.</dd></div>
              <div><dt className="font-medium">Next charge or access end</dt><dd>When renewal is scheduled, or when access ends if renewal was canceled. The 48-hour trial reminder uses the confirmed trial end.</dd></div>
              <div><dt className="font-medium">Pending change</dt><dd>A scheduled change and its effective date, when supplied by the billing store.</dd></div>
              <div><dt className="font-medium">Purchase verification</dt><dd>A pending check holds checkout to avoid a duplicate charge. A confirmed purchase can restore access on another device signed in to the same BTA account.</dd></div>
            </dl>
          </details>
          <SubscriptionPreview input={input} button={button} row={row} />
        </details>
      )}
    </div>
  );
}
