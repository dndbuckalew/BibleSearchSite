"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import StudyPanel from "./StudyPanel";
import Link from "next/link";
import { accountsEnabled, type BtaSession } from "./AccountSession";
import { accountApiUrl } from "../lib/accountApi";
import { saveResultsPdf, type DownloadPreference } from "../lib/resultsPdf";
import ExpandableSection from "./ExpandableSection";
import ListeningControls, { listeningStatus } from "./ListeningControls";
import { useResultsReader } from "../lib/useResultsReader";
import type { StreamData, SectionName } from "../lib/btaApi";

export const sectionNames = ["scripture", "summary", "context", "reflection"] as const;
const title = (name: SectionName) => name.charAt(0).toUpperCase() + name.slice(1);

const previewLimit = 240;

function sectionPreview(text: string) {
  if (text.length <= previewLimit) return text;
  const firstParagraph = text.split(/\r?\n\s*\r?\n/, 1)[0];
  if (firstParagraph.length <= previewLimit) return firstParagraph.trimEnd() + "…";
  const prefix = text.slice(0, previewLimit);
  const wordBoundary = prefix.search(/\s+\S*$/);
  return (wordBoundary > 0 ? prefix.slice(0, wordBoundary) : prefix).trimEnd() + "…";
}

type AccordionState = { resultId: number; sections: Partial<Record<SectionName, boolean>> };

export type ActiveResult = {
  id: number;
  question: string;
  status: "pending" | "complete" | "partial" | "interrupted" | "failed";
  data: StreamData;
  ready: SectionName[];
  failed: SectionName[];
  code?: string;
  escalation?: string;
  announcement: string;
  accountId?: string;
  studyId?: string;
};

export default function IncrementalReader({
  result, session, onEdit, onStop, onExplore, onReturn, onRetry, restoreFocus,
}: {
  result: ActiveResult;
  session?: BtaSession | null;
  onEdit: () => void;
  onStop: () => void;
  onExplore: (reference: string, index: number) => void;
  onReturn?: () => void;
  onRetry?: () => void;
  restoreFocus?: number;
}) {
  const reader = useResultsReader(String(result.id));
  // Keep the original accordion state while a separate passage result is visible.
  const view = onReturn ? "passage" : "original";
  const [accordions, setAccordions] = useState<Partial<Record<typeof view, AccordionState>>>({});
  const accordion = accordions[view];
  const openSections = accordion?.resultId === result.id ? accordion.sections : {};
  const setSectionOpen = (name: SectionName, open: boolean) => {
    setAccordions(previous => {
      const saved = previous[view];
      const sections = saved?.resultId === result.id ? saved.sections : {};
      return { ...previous, [view]: { resultId: result.id, sections: { ...sections, [name]: open } } };
    });
  };
  const heading = useRef<HTMLHeadingElement>(null);
  const referenceButtons = useRef(new Map<number, HTMLButtonElement>());
  useEffect(() => {
    const target = restoreFocus === undefined ? null : referenceButtons.current.get(restoreFocus);
    (target ?? heading.current)?.focus();
  }, [result.id, restoreFocus]);

  const { data, status, ready, failed } = result;
  const provenance = data.scripture_provenance;
  const verses = data.verses ?? [];
  const scriptureTitle = provenance ? "Scripture · " + provenance.edition_label : "Scripture";
  const texts: Record<SectionName, string> = {
    scripture: verses.map(verse => verse.reference + ". " + verse.text).join("\n\n"),
    summary: data.summary ?? "",
    context: [data.context, data.context_exploration].filter(Boolean).join("\n\n"),
    reflection: data.reflection ?? "",
  };
  const complete = status === "complete";
  const eligibleToken = complete && !result.escalation && session &&
    result.accountId === session.accountId ? session.token : undefined;
  const [access, setAccess] = useState<{
    token: string; resultId: number; reason?: string; preference?: DownloadPreference;
  }>();
  const [studyOpen,setStudyOpen]=useState("");
  const [studyLabel,setStudyLabel]=useState("");
  const studyTrigger = useRef<HTMLButtonElement>(null);
  const contextDetails = useId();
  const studyPanelId = useId();
  const canStudy = !!(eligibleToken && result.studyId && process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS === "1");
  // Anchor only a visible, authorized panel for this reading, never a new result.
  const contextAnchor = useRef<{
    toggle: HTMLButtonElement;
    trigger: HTMLButtonElement;
    top: number | null;
  } | null>(null);
  function toggleStudyContext(toggle: HTMLButtonElement) {
    const trigger = studyTrigger.current;
    if (trigger) {
      const rect = trigger.getBoundingClientRect();
      const visible = rect.top >= 0 && rect.bottom <= window.innerHeight;
      contextAnchor.current = {
        toggle, trigger,
        top: visible && trigger.getAttribute("aria-expanded") === "true" ? rect.top : null
      };
    }
    setSectionOpen("context", !openSections.context);
  }
  useLayoutEffect(() => {
    const anchor = contextAnchor.current;
    contextAnchor.current = null;
    if (!anchor || anchor.trigger !== studyTrigger.current || !anchor.toggle.isConnected) return;
    if (anchor.top !== null && anchor.trigger.getAttribute("aria-expanded") === "true") {
      const shift = anchor.trigger.getBoundingClientRect().top - anchor.top;
      if (Math.abs(shift) >= 1) window.scrollBy({top:shift, behavior:"instant"});
      return;
    }
    const rect = anchor.toggle.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > window.innerHeight)
      anchor.toggle.scrollIntoView({block:"nearest"});
  }, [openSections.context, result.id, result.studyId]);

  function jumpToStudy() {
    const button = studyTrigger.current;
    if (!button) return;
    if (button.getAttribute("aria-expanded") === "false") button.click();
    button.focus({preventScroll:true});
    button.scrollIntoView({block:"start", behavior:"instant"});
  }
  const [saveMessage, setSaveMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const saveInProgress = useRef(false);

  useEffect(() => {
    setSaveMessage("");
    if (!eligibleToken) return;
    const controller = new AbortController();
    const read = async (path: string) => {
      const url = accountApiUrl(path);
      if (!url) throw new Error("Account settings are unavailable.");
      const response = await fetch(url, {
        cache: "no-store",
        headers: { Authorization: "Bearer " + eligibleToken },
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Account settings could not be checked.");
      return response.json();
    };
    void Promise.all([read("/accounts/stay-connected"), read("/accounts/settings")]).then(([profile, settings]) => {
      if (controller.signal.aborted) return;
      const reason = !profile.profile_confirmed ? "Confirm and save your profile before downloading."
        : !settings.storage_saved ? "Save your Storage and downloads settings first." : undefined;
      setAccess({ token: eligibleToken, resultId: result.id, reason,
        preference: settings.result_download === "prompt" ? "prompt" : "downloads" });
    }).catch(() => {
      if (!controller.signal.aborted) setAccess({ token: eligibleToken, resultId: result.id,
        reason: "BTA could not check your account settings. Sign in again or reopen the result." });
    });
    return () => controller.abort();
  }, [eligibleToken, result.id]);

  const currentAccess = access?.token === eligibleToken && access?.resultId === result.id ? access : undefined;
  const saveReason = !session ? "Sign in to save eligible results."
    : !complete || result.escalation ? "Only complete results can be downloaded."
    : !eligibleToken ? "Run the search while signed in to this account to download the result."
    : !currentAccess ? "Checking your profile and storage settings…"
    : currentAccess.reason;
  const preference = currentAccess?.preference;

  async function downloadResult() {
    if (saveReason || !preference || saveInProgress.current) return;
    saveInProgress.current = true;
    setSaving(true);
    setSaveMessage("");
    try {
      const outcome = await saveResultsPdf(result.question, sectionNames.map((name) => ({
        heading: name === "scripture" ? scriptureTitle : title(name),
        text: texts[name],
      })), preference);
      if (outcome === "saved") setSaveMessage("PDF saved to the location you chose.");
      if (outcome === "downloaded") setSaveMessage("Check your browser’s downloads for the PDF. You can move it from there.");
      if (outcome === "cancelled") setSaveMessage("Save cancelled.");
    } catch {
      setSaveMessage("BTA couldn’t save the PDF. Try again or choose browser download settings.");
    } finally {
      saveInProgress.current = false;
      setSaving(false);
    }
  }
  const stopAnd = (action: () => void) => { reader.stop(); action(); };

  return (
    <section className="space-y-6">
      <h2 tabIndex={-1} ref={heading} className="text-2xl font-semibold">
        {onReturn ? "Passage exploration" : "Scripture & Reflection"}
      </h2>
      <p className="whitespace-pre-wrap" dir="auto"><strong>Your question</strong>{"\n"}{result.question}</p>
      <div className="flex flex-wrap gap-2">
        {onReturn && <button className="bta-button" onClick={() => stopAnd(onReturn)}>Back to original result</button>}
        <button className="bta-button" onClick={() => stopAnd(onEdit)}>Edit question</button>
        {status === "pending" && <button className="bta-button" onClick={onStop}>Stop waiting</button>}
        <button className="bta-button" onClick={() => stopAnd(onEdit)}>Back to Home</button>
      </div>
      {accountsEnabled && (!studyOpen || studyOpen!==result.studyId || !eligibleToken) && (
        <div className="sticky top-0 z-10 flex flex-wrap items-center gap-x-3 rounded bg-white px-2 py-1">
          <button type="button" className="bta-button" disabled={!!saveReason || !preference || saving}
            onClick={() => void downloadResult()} aria-describedby="save-results-help">
            {saving ? "Saving PDF…" : "Save results"}
          </button>
          <p id="save-results-help" className="text-sm text-neutral-700">
            {saveReason ?? "Download one searchable PDF. BTA does not keep a copy."}
            {saveReason && <>{" "}<Link href="/stay-connected" className="text-blue-700 underline">Review account settings</Link></>}
          </p>
          {saveMessage && <p role="status" className="text-sm">{saveMessage}</p>}
        </div>
      )}
      <p role="status" aria-live="polite">{result.announcement}</p>
      {(result.code === "source_unavailable" || result.code === "edition_unverified") && onRetry &&
        <button className="bta-button" onClick={onRetry}>Retry</button>}
      {result.escalation && <p>{result.escalation}</p>}
      {data.intent_reaffirmation && <p>{data.intent_reaffirmation}</p>}
      {complete && <ListeningControls reader={reader} selection="entire" label="Entire Response"
        text={sectionNames.map(name => title(name) + ". " + texts[name]).join("\n\n")} />}
      <p role="status" className="text-sm text-neutral-600">
        {reader.state.available === false ? "Listening is unavailable in this browser. You can continue reading the response."
          : reader.state.message || listeningStatus(reader.state.phase, reader.state.selection, reader.state.selection ?? "")}
      </p>
      {!result.escalation && sectionNames.map(name => {
        const sectionTitle = name === "scripture" ? scriptureTitle : title(name);
        const arrived = ready.includes(name) || failed.includes(name);
        const text = texts[name];
        const preview = name === "scripture" ? "" : sectionPreview(text);
        // Keep commentary mounted independently of the Context disclosure.
        const contextWithStudy = name === "context" && canStudy && preview !== text;
        return <section key={name} aria-label={title(name)} className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xl font-medium">{sectionTitle}</h3>
            {texts[name] && <ListeningControls reader={reader} selection={name} label={sectionTitle} text={texts[name]} />}
          </div>
          {name === "scripture" && provenance && <p>Source: {provenance.source_label}</p>}
          {name === "scripture" ? verses.map((verse, index) => <p key={index} className="whitespace-pre-line">
            {complete ? <button type="button" className="font-semibold underline underline-offset-2"
              ref={element => { if (element) referenceButtons.current.set(index, element); else referenceButtons.current.delete(index); }}
              onClick={() => stopAnd(() => onExplore(verse.reference, index))}>{verse.reference}</button>
              : <strong>{verse.reference}</strong>}{" — "}{verse.text}
          </p>) : contextWithStudy ? (
            <div className="space-y-2">
              <p hidden={!!openSections.context} className="whitespace-pre-wrap break-words" dir="auto">{preview}</p>
              <div className="sticky top-0 z-[5] flex flex-wrap items-center gap-x-4 gap-y-1 bg-white py-2">
                <button type="button" aria-expanded={!!openSections.context} aria-controls={contextDetails}
                  className="text-base font-semibold text-blue-700 underline hover:text-blue-900"
                  onClick={event=>toggleStudyContext(event.currentTarget)}>
                  {openSections.context ? "Show Less" : "More"}
                </button>
                {openSections.context && <button type="button" className="font-semibold text-blue-700 underline"
                  aria-controls={studyPanelId} onClick={jumpToStudy}>
                  {studyOpen===result.studyId ? "Return to "+(studyLabel || "commentary") : "Explore commentary"}
                </button>}
              </div>
              <div id={contextDetails} hidden={!openSections.context}>
                <p className="whitespace-pre-wrap break-words" dir="auto">{text}</p>
              </div>
            </div>
          ) : text && (preview === text
            ? <p className="whitespace-pre-wrap break-words" dir="auto">{text}</p>
            : <ExpandableSection
                open={openSections[name] ?? false}
                onToggle={open => setSectionOpen(name, open)}
                preview={openSections[name] ? null : <p className="whitespace-pre-wrap break-words" dir="auto">{preview}</p>}
                expanded={<p className="whitespace-pre-wrap break-words" dir="auto">{text}</p>}
              />)}
          {name === "scripture" && data.scripture_issues?.map((issue, index) =>
            <p key={index}>{issue.reference}: {issue.code === "missing_passage" ? "Passage not found." : "Scripture could not be verified."}</p>)}
          {failed.includes(name) ? <p>{title(name)} couldn’t be prepared.</p>
            : !arrived && <p>{status === "pending" ? "Preparing " + title(name) + "…" : "This section was not completed."}</p>}
          {name === "context" && eligibleToken && result.studyId && process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS === "1" &&
            <StudyPanel key={result.studyId} panelId={studyPanelId} trigger={studyTrigger} onLabel={setStudyLabel} render={result.studyId} token={eligibleToken} preference={preference} saveReason={saveReason} onPanel={setStudyOpen}
              refs={verses.map(v=>v.reference)} explore={i=>stopAnd(()=>onExplore(verses[i].reference,i))} />}
        </section>;
      })}
    </section>
  );
}
