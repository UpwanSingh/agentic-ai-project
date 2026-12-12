import type { RunStatus } from "@/lib/api";
import { STATUS_LABEL } from "@/lib/format";

const TONE: Record<RunStatus, string> = {
  queued: "bg-neel-wash text-neel",
  running: "bg-neel-wash text-neel",
  awaiting_review: "bg-caution-wash text-caution",
  completed: "bg-neel-wash text-neel",
  approved: "bg-gain-wash text-gain",
  rejected: "bg-rule-soft text-graphite",
  failed: "bg-loss-wash text-loss",
};

export function StatusBadge({ status }: { status: RunStatus }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap ${TONE[status]}`}>
      {(status === "running" || status === "queued") && <span className="marker-running size-1.5 rounded-full bg-neel" />}
      {STATUS_LABEL[status]}
    </span>
  );
}
