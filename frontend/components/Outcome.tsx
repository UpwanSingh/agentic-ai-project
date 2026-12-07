import type { RunRow } from "@/lib/api";

/** Compact supporting / cautionary balance for a finished run. */
export function Outcome({ run }: { run: RunRow }) {
  if (run.bull === null || run.bear === null) return <span className="text-graphite">Not concluded</span>;
  const total = Math.max(run.bull + run.bear, 1);
  return (
    <div className="min-w-[9rem]">
      <div className="flex h-1.5 overflow-hidden rounded-full bg-rule-soft" aria-hidden>
        <span className="bg-gain" style={{ width: `${(run.bull / total) * 100}%` }} />
        <span className="ml-auto bg-loss" style={{ width: `${(run.bear / total) * 100}%` }} />
      </div>
      <div className="mt-1 text-xs text-graphite">
        {run.bull} supporting, {run.bear} cautionary
        {run.conflicts ? `, ${run.conflicts} ${run.conflicts === 1 ? "disagreement" : "disagreements"}` : ""}
      </div>
    </div>
  );
}
