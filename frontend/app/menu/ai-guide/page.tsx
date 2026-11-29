import Link from "next/link";
import { BtaHelpPreviewButton } from "../../components/BtaHelpWorkspace";
import WorkspaceHome from "../../components/WorkspaceHome";

export default function AiGuidePage() {
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <WorkspaceHome />
      <h2 className="text-3xl font-bold">AI Guide</h2>
      <p>Use BTA’s built-in AI or choose Use my own AI under System Settings. The AI connection section explains how to try the local demo.</p>
      <BtaHelpPreviewButton />
      <div className="flex flex-wrap gap-4">
        <Link href="/menu/faqs" className="text-blue-800 underline">FAQs</Link>
        <a href="mailto:info@bibleta.com" className="text-blue-800 underline">Email BTA Support</a>
      </div>
    </div>
  );
}
