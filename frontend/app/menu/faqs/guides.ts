import type { Guide } from "../../components/StudyGuide";

export const reading: Guide[] = [
  { question: "Where should I begin with a Scripture result?",
    answer: "Start with the passage. Then open any section that helps you explore your question.",
    heading: "Reading at your own pace",
    note: "If a phrase catches your attention, select the Scripture reference to spend more time with that passage.",
    sections: [
      { title: "What does the passage say?", text: "Read the verses together. Summary offers a short explanation. Compare it with the wording of the passage, especially when a word or idea surprises you." },
      { title: "Who is speaking, and to whom?", text: "Context helps you explore the setting. Look for the people involved, what has just happened and what comes next." },
      { title: "What stays with you?", text: "Reflection gives you a place to pause. You might return to one verse or bring a question to a trusted friend or study group." }
    ] },
  { question: "How can I check an explanation?",
    answer: "Compare it with the passage and read the surrounding verses. AI can make mistakes.",
    heading: "Checking a point for yourself",
    note: "A helpful question to ask is “Which words in the passage support this idea?”",
    sections: [
      { title: "Follow the reference", text: "Select the reference in a completed result. Read the passage before and after the verse. Notice whether a promise, question or instruction is addressed to a particular person." },
      { title: "Ask a more specific question", text: "For example, after reading John 3:16, you might explore John 3:16–17 together. What does the next verse add to your understanding?" }
    ] },
  { question: "What goes into a saved Scripture PDF?",
    answer: "The PDF includes your question, Scripture, Summary, Context and Reflection.",
    heading: "Keeping a copy of your study",
    note: "Your question is included. Choose a location where you are comfortable keeping personal reflections.",
    sections: [
      { title: "Before you save", text: "Sign in, confirm your profile and choose a download preference under Storage and downloads. Wait for the result to finish." },
      { title: "Finding the file", text: "Select Save results. If your browser offers a location picker, choose a folder. Otherwise check Downloads. You can move the file later." }
    ] }
];

export const preview: Guide[] = [
  { question: "How do I explore a scholar’s notes?",
    answer: "Open Explore commentary below Context and choose an available historical scholar.",
    heading: "Exploring a second perspective",
    note: "Where available, Save commentary downloads the selected scholar’s notes and citations. Return to Scripture results to save your original reading.",
    sections: [
      { title: "Choose a source", text: "A historical commentary may use the language and concerns of an earlier church community. Look at the cited passage alongside your original question. You can change sources while reading." },
      { title: "Why might a reference be missing?", text: "A scholar may discuss a whole chapter without addressing your particular question. If a match cannot be verified, try another source or return to Scripture. A missing match does not mean the scholar disagrees." }
    ],
    rows: [
      ["Passage coverage", "The work covers this verse or a passage containing it."],
      ["Primary reference", "A closely focused note matches the topic of your question."],
      ["Supporting reference", "A wider discussion connects to the topic and context."],
      ["No matching material", "No verified match was found for this source and request."]
    ] }
];