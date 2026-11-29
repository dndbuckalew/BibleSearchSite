"use client";

import { accountApiUrl } from "../lib/accountApi";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

const HelpContext = createContext<{
  isOpen: boolean;
  openPanel: (button: HTMLButtonElement) => void;
  closePanel: () => void;
} | null>(null);

export function BtaHelpPreviewButton() {
  const help = useContext(HelpContext);
  if (!help) return null;
  return (
    <button id="chatbot" type="button" aria-expanded={help.isOpen}
      aria-controls="bta-help-panel" onClick={(event) => help.isOpen ? help.closePanel() : help.openPanel(event.currentTarget)}
      className="min-h-11 rounded bg-blue-700 px-4 py-2 font-semibold text-white">
      AI chatbot preview
    </button>
  );
}

export default function BtaHelpWorkspace({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const showHelp = process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS === "1" || pathname === "/menu/ai-guide";
  const [isOpen, setIsOpen] = useState(false);
  const opener = useRef<HTMLButtonElement | null>(null);
  const panelTitle = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (isOpen) panelTitle.current?.focus();
    else opener.current?.focus();
  }, [isOpen]);

  function openPanel(button: HTMLButtonElement) {
    opener.current = button;
    setIsOpen(true);
  }

  function closePanel() {
    setIsOpen(false);
    pendingAnswer.current?.abort();
    setAsking(false);
    setHowToOpen(false);
    setHowToAnswer("");
    setUnanswered(false);
    setGapState("idle");
    if (questionInput.current) questionInput.current.value = "";
  }

  const [topics, setTopics] = useState<Record<string, string>>({});
  const [topic, setTopic] = useState<string | null>(null);
  const [howToOpen, setHowToOpen] = useState(false);
  const [howToAnswer, setHowToAnswer] = useState("");
  const [asking, setAsking] = useState(false);
  const [unanswered, setUnanswered] = useState(false);
  const [gapState, setGapState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const pendingAnswer = useRef<AbortController | null>(null);
  const topicsUrl = accountApiUrl("/help/topics");
  const questionInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen && howToOpen) questionInput.current?.focus();
  }, [isOpen, howToOpen]);

  useEffect(() => {
    if (!isOpen || !topicsUrl) return;
    const request = new AbortController();
    fetch(topicsUrl, { signal: request.signal })
      .then((response) => response.ok ? response.json() : {})
      .then(setTopics)
      .catch(() => {});
    return () => request.abort();
  }, [topicsUrl, isOpen]);

  async function askHowTo(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = questionInput.current?.value.trim() ?? "";
    if (!question || asking) return;
    if (questionInput.current) questionInput.current.value = "";
    const request = new AbortController();
    pendingAnswer.current = request;
    setAsking(true);
    setUnanswered(false);
    setGapState("idle");
    try {
      if (!topicsUrl) throw new Error();
      const response = await fetch(accountApiUrl("/help/how-to")!, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }), signal: request.signal,
      });
      if (!response.ok) throw new Error();
      const { answer } = await response.json();
      if (!request.signal.aborted) {
        setUnanswered(answer === null);
        setHowToAnswer(answer ??
        "I couldn't find that in BTA’s help guide. Try asking about sign-in, AI, language, voice, or storage. You can also check the FAQs or contact BTA Support.");
      }
    } catch {
      if (!request.signal.aborted) setHowToAnswer("BTA Help is unavailable right now. Try the FAQs or email BTA Support.");
    } finally {
      if (pendingAnswer.current === request) {
        pendingAnswer.current = null;
        setAsking(false);
      }
    }
  }

  async function sendHelpGap(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const area = new FormData(event.currentTarget).get("area");
    if (!area || gapState === "sending" || gapState === "sent") return;
    setGapState("sending");
    try {
      const response = await fetch(accountApiUrl("/help/gaps")!, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ area }),
      });
      if (!response.ok) throw new Error();
      setGapState("sent");
    } catch {
      setGapState("error");
    }
  }

  return (
    <HelpContext.Provider value={{ isOpen, openPanel, closePanel }}>
      {children}
      {showHelp && <div className="pointer-events-none sticky bottom-3 z-50 mt-auto flex w-full justify-end">
      <button type="button" aria-expanded={isOpen} aria-controls="bta-help-panel"
        onClick={(event) => openPanel(event.currentTarget)}
        className={`pointer-events-auto inline-flex min-h-12 flex-col items-center justify-center gap-0 rounded-lg bg-transparent px-4 py-2 font-semibold text-slate-800 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 ${isOpen ? "invisible" : ""}`}>
        <svg aria-hidden="true" width="54" height="54" viewBox="0 0 48 48" fill="none">
          <path fill="#574039" d="M11 22C10 10 16 4 24 4c9 0 14 6 13 17l2 13c-5 4-25 4-30 0l2-12Z" />
          <path fill="#517773" d="M4 47a15 15 0 0 1 15-13h10a15 15 0 0 1 15 13H4Z" />
          <path fill="#D99977" d="M19 29h10v7a5 5 0 0 1-10 0v-7Z" />
          <path fill="#F2BD98" d="M14 19c6-1 10-4 13-8 2 4 5 6 7 8v4c0 7-5 11-10 11s-10-4-10-11v-4Z" />
          <path stroke="#47332F" strokeWidth="1.7" strokeLinecap="round" d="M19 23h.2m9.6 0h.2" />
          <path stroke="#934F48" strokeWidth="1.3" strokeLinecap="round" d="M21 28a4 4 0 0 0 6 0" />
        </svg>
        <span className="sr-only">Ask April</span>
        <svg aria-hidden="true" width="90" height="26" viewBox="0 0 90 26">
          <path id="bta-ask-april-label-arc" d="M9 13 Q45 31 81 13" fill="none" />
          <text className="font-normal text-blue-700" fill="currentColor" fontSize="18" textAnchor="middle">
            <textPath href="#bta-ask-april-label-arc" startOffset="50%">Ask April</textPath>
          </text>
        </svg>
      </button>
      <section id="bta-help-panel" hidden={!isOpen} aria-labelledby="bta-help-heading"
        className="pointer-events-auto absolute right-0 bottom-full z-50 mb-2 w-full max-h-[65dvh] overflow-auto rounded-lg border border-blue-200 bg-blue-50 p-4 shadow-xl sm:w-96"
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.stopPropagation();
            closePanel();
          }
        }}>
        <div className="flex items-center justify-between gap-3">
          <h3 ref={panelTitle} tabIndex={-1} id="bta-help-heading" className="text-xl font-semibold">
            Ask April
          </h3>
          <button type="button" className="min-h-11 rounded px-3 text-blue-800 underline"
            onClick={closePanel}>Close</button>
        </div>
        <p className="my-3">Hi, I’m April, your BTA guide. What can I help you with?</p>
        <div className="mb-4">
          <button type="button" aria-expanded={howToOpen} aria-controls="bta-how-to"
            onClick={() => {
              setTopic(null);
              setHowToOpen((open) => !open);
            }}
            className="min-h-11 rounded bg-blue-700 px-3 font-semibold text-white">How To</button>
        </div>
        <div id="bta-how-to" hidden={!howToOpen} className="mt-4">
          <form onSubmit={askHowTo} className="space-y-2">
            <label className="block font-medium" htmlFor="bta-how-to-question">Ask how to use BTA</label>
            <input ref={questionInput} id="bta-how-to-question" className="w-full rounded border bg-white px-3 py-2"
              placeholder="How do I change the language?" maxLength={240} required />
            <p className="text-sm text-neutral-700">Leave out personal details and API keys.</p>
            <button type="submit" className="min-h-11 rounded bg-blue-700 px-4 text-white" disabled={asking}>{asking ? "Looking up help…" : "Ask"}</button>
          </form>
          {howToAnswer && <div className="mt-3 rounded bg-white p-3">
            <p role="status">{howToAnswer}</p>
            {unanswered && (gapState === "sent" ? (
              <p role="status" className="mt-3">Thanks. We recorded the topic for review.</p>
            ) : (
              <form onSubmit={sendHelpGap} className="mt-3 space-y-2">
                <label htmlFor="bta-help-gap" className="block font-medium">Suggest a help topic</label>
                <select id="bta-help-gap" name="area" defaultValue="" required className="w-full rounded border bg-white px-2">
                  <option value="" disabled>Choose a topic</option>
                  <option value="account">Account and sign-in</option>
                  <option value="ai">AI setup</option>
                  <option value="language">Language</option>
                  <option value="voice">Microphone and read-aloud</option>
                  <option value="storage">Storage and downloads</option>
                  <option value="other">Other BTA help</option>
                </select>
                <p className="text-sm">BTA records the topic you choose. Your question text is not saved.</p>
                <button type="submit" disabled={gapState === "sending"} className="min-h-11 rounded bg-blue-700 px-3 text-white">
                  Suggest topic
                </button>
                {gapState === "error" && <p role="alert">We couldn’t record the topic. Please try again.</p>}
              </form>
            ))}
            <div className="mt-2 flex flex-wrap gap-4 text-sm">
              <Link href="/menu/faqs" className="text-blue-800 underline">Read the FAQs</Link>
              <a href="mailto:info@bibleta.com" className="text-blue-800 underline">Email BTA Support</a>
            </div>
          </div>}
        </div>
        <h4 className="mb-2 mt-4 font-semibold">Common help topics</h4>
        <div className="flex flex-wrap gap-2">
          {Object.keys(topics).map((item) => (
            <button key={item} type="button" onClick={() => { setHowToOpen(false); setTopic(item); }}
              className="min-h-11 rounded bg-white px-3 text-blue-800 hover:underline">{item}</button>
          ))}
        </div>
        {topic && <p role="status" className="mt-3 leading-relaxed">{topics[topic]}</p>}
      </section>
      </div>}
    </HelpContext.Provider>
  );
}
