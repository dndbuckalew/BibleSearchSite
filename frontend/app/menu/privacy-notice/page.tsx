import Link from "next/link";
import PrivacyNotice from "../../components/PrivacyNotice";
import WorkspaceHome from "../../components/WorkspaceHome";

export default function PrivacyNoticePage() {
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <WorkspaceHome />
      <h2 className="text-3xl font-bold">Privacy Notice</h2>
      <PrivacyNotice />
      <Link href="/stay-connected" className="bta-button">Review your account and email preferences</Link>
    </div>
  );
}
