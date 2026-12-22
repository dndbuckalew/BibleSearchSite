"use client";

import { useRef, useState } from "react";
import styles from "./StudyGuide.module.css";

export type Guide = {
  question: string;
  answer: string;
  heading: string;
  note: string;
  sections: { title: string; text: string }[];
  rows?: [string, string][];
};

export default function StudyGuide({ guide }: { guide: Guide }) {
  const [reading, setReading] = useState(false);
  const link = useRef<HTMLButtonElement>(null);

  function toggle(next: boolean) {
    if (!next) {
      link.current?.focus({ preventScroll: true });
      link.current?.scrollIntoView({ block: "center" });
    }
    setReading(next);
  }
  return <details className={styles.topic} onToggle={event => {
    if (!event.currentTarget.open) setReading(false);
  }}>
    <summary>{guide.question}</summary>
    <p>{guide.answer}</p>
    <button ref={link} type="button" aria-expanded={reading} onClick={() => toggle(!reading)}>
      {reading ? "Close guide" : "Learn more"}<span className="sr-only"> about {guide.heading}</span>
    </button>
    {reading && <article>
      <h4 tabIndex={-1} ref={element => { if (element) { element.focus({ preventScroll: true }); element.scrollIntoView({ block: "nearest" }); } }}>{guide.heading}</h4>
      <aside>{guide.note}</aside>
      {guide.sections.map(section => <section key={section.title}>
        <h5>{section.title}</h5><p>{section.text}</p>
      </section>)}
      {guide.rows && <table><caption>Reading the labels</caption>
        <thead><tr><th scope="col">Label</th><th scope="col">What it means</th></tr></thead>
        <tbody>{guide.rows.map(([name,text]) => <tr key={name}><th scope="row">{name}</th><td>{text}</td></tr>)}</tbody>
      </table>}
      <button type="button" onClick={() => toggle(false)}>Return to FAQ</button>
    </article>}
  </details>;
}