import StudyGuide from "../../components/StudyGuide";
import { reading, preview } from "./guides";
import Link from "next/link";
import WorkspaceHome from "../../components/WorkspaceHome";

const faqSections = [
  {
    title: "Your BTA Account and sign-in",
    questions: [
      ["What is my BTA account used for?", "Your account helps BTA recognize you across supported devices, keep your preferences, and find your subscription. Use the same BTA account when you reinstall or change devices."],
      ["Why does BTA ask for my email?", "BTA uses your verified email to send your six-digit sign-in code and help you recover access to the right account. Subscribers do not need a BTA password. Email updates are a separate choice."],
      ["Why am I missing a sign-in code?", "Check the email you entered and look in your spam or junk folder. If you still cannot find the code, request a new one. In the local preview, the code is shown on the sign-in page."],
      ["Why did BTA sign me out?", "The subscriber session ends after 30 minutes of inactivity. BTA warns you two minutes before sign-out. Select Stay signed in to continue, or sign in with a fresh code if the session has ended."],
    ],
  },
  {
    title: "User Profile and email updates",
    questions: [
      ["Do I need to fill out my profile?", "You can skip profile setup and ask Scripture questions with the defaults. Your verified sign-in email already appears in User Profile. Additional details such as your name, contact type, organization, city, and state are optional. To update them later, open User Profile and select Save profile."],
      ["Where is my BTA Account ID?", "Sign in and open User Profile. Select Copy beside BTA Account ID if support asks for it. It helps us find your exact record when names are similar."],
      ["How do I turn email updates on or off?", "In User Profile, open Email updates. Check the box to receive occasional news and product updates, or uncheck it to stop them. Select Save profile to confirm your choice. Sign-in codes are separate from these updates."],
    ],
  },
  {
    title: "App stores and subscriptions",
    questions: [
      ["What does App store in my profile mean?", "It shows where you originally signed up, such as Apple App Store, Google Play, or Microsoft Store. For an existing subscription, use the billing store shown for that purchase to manage renewal or payment."],
      ["What is included in the monthly or yearly plan?", "Both billing periods are for the same BTA plan. Review the features, actual price, and any applicable trial and tax details before confirming at store checkout. Billing examples in the local preview are simulated."],
      ["How do the trial and cancellation work?", "If your store offers an eligible seven-day trial, review when billing starts and the cancellation deadline before accepting. Manage cancellation in the store that bills you. BTA plans to show an in-app reminder 48 hours before the trial ends."],
      ["Do I need to buy BTA again on another device?", "Sign in to the same BTA account first. If access is missing after moving devices or reinstalling, use Restore purchase when available and follow the instructions for your original store. Ask support for help if verification is still pending."],
      ["Where do I change my plan or fix a payment?", "Manage renewal, billing-period changes, and payment problems through the store that billed you. Once BTA verifies the result, it updates your subscription access."],
    ],
  },
  {
    title: "System Settings",
    questions: [
      ["Can I use BTA with the default settings?", "Yes. You can ask Scripture questions and read answers with the defaults. To make changes, sign in, open Your BTA Account, choose System Settings, and select Save settings when you finish."],
    ],
  },
  {
    title: "AI preference and AI connection",
    questions: [
      ["How do I open the AI provider section?", "Go to Your BTA Account, open System Settings and AI preference, then choose Use my own AI. Open AI connection to see provider setup. You can switch back to BTA’s built-in AI anytime."],
      ["What is an AI key and where do I get it?", "An AI key lets an app connect to your account with an AI provider. For providers that use keys, sign in to the provider’s official developer site and look for API keys or developer settings. For OpenAI, use the API key page linked below. Check the provider’s API billing terms. In the local BTA preview, use only the demo key shown in AI connection. Keep real keys out of emails and support chats."],
    ],
  },
  {
    title: "Language preference",
    questions: [
      ["How do I change my preferred language?", "Open Language preference under System Settings. Choose BTA default, English, or Spanish and select Save settings. The current preview remembers your choice. The app and results display in their usual language."],
    ],
  },
  {
    title: "Voice selection",
    questions: [
      ["How do I use the microphone or listen to an answer?", "Use the microphone beside the question box to dictate, or use the listening controls on a result to hear it read aloud. Voice selection and the voice test controls in System Settings are planned for a later release."],
    ],
  },
  {
    title: "Storage and downloads",
    questions: [
      ["Why is Save results unavailable?", "Open Your BTA Account and select Save profile. Then open System Settings, choose a download preference under Storage and downloads, and select Save settings. You can download completed results as PDF files with either AI option."],
      ["Where can I keep my question history?", "Open Storage and downloads under System Settings. Choose On this device and save your settings to set your preference. Question history starts off. The local preview saves the preference only."],
    ],
  },
];

export default function FaqPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <WorkspaceHome />
      <h2 className="text-3xl font-bold">FAQs</h2>
      <details className="rounded bg-white p-4">
        <summary className="cursor-pointer text-lg font-semibold">Reading and saving Scripture</summary>
        {[...reading, ...(process.env.NEXT_PUBLIC_BTA_STAGE_STUDY === "1" ? preview : [])].map(guide =>
          <StudyGuide key={guide.question} guide={guide} />)}
      </details>
      {faqSections.map(({ title, questions }) => (
        <details key={title} className="rounded bg-white p-4">
          <summary className="cursor-pointer text-lg font-semibold">{title}</summary>
          <div className="mt-3 space-y-3 pl-3">
            {questions.map(([question, answer]) => (
              <details key={question}>
                <summary className="cursor-pointer font-medium">{question}</summary>
                <p className="mt-2 leading-relaxed">{answer}</p>
                {question === "What is an AI key and where do I get it?" && (
                  <a href="https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key"
                    className="mt-2 inline-block text-blue-800 underline">OpenAI API key instructions</a>
                )}
              </details>
            ))}
          </div>
        </details>
      ))}
      <div className="flex flex-wrap gap-4">
        <Link href="/menu/privacy-notice" className="text-blue-800 underline">Privacy Notice</Link>
        <Link href="/menu/ai-guide" className="text-blue-800 underline">AI Guide and chatbot preview</Link>
        <a href="mailto:info@bibleta.com" className="text-blue-800 underline">Email BTA Support</a>
      </div>
    </div>
  );
}
