import Link from "next/link";

export default function WorkspaceHome({ guideToQuestion = false, onHome }: {
  guideToQuestion?: boolean;
  onHome?: () => void;
} = {}) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-end gap-3">
      {guideToQuestion && (
        <p role="status" className="text-sm font-medium text-blue-900">
          Select Home to ask a question.
        </p>
      )}
      <Link
        href="/"
        onClick={onHome}
        className={guideToQuestion
          ? "inline-flex min-h-11 items-center rounded bg-blue-700 px-5 py-2 font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
          : "bta-button"}
      >
        Home
      </Link>
    </div>
  );
}
