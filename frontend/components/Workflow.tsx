import type { ActivityEvent, AgentName, RunDetail } from "@/lib/api";
import { AGENT_LABEL, formatTime } from "@/lib/format";

type StepState = "pending" | "running" | "done" | "waiting" | "failed";

const STEPS: { agent: AgentName; label: string; parallelWith?: AgentName }[] = [
  { agent: "orchestrator", label: "Plan the research" },
  { agent: "financial", label: "Financial analyst", parallelWith: "news" },
  { agent: "news", label: "News and sentiment", parallelWith: "financial" },
  { agent: "risk", label: "Risk reviewer" },
  { agent: "human", label: "Your review" },
  { agent: "thesis", label: "Thesis and report" },
];

function stepState(agent: AgentName, events: ActivityEvent[], status: RunDetail["run"]["status"]): StepState {
  if (agent === "human") {
    if (status === "awaiting_review") return "waiting";
    return events.some((e) => e.agent === "human" && e.kind === "decision") ? "done" : "pending";
  }
  const own = events.filter((e) => e.agent === agent && (e.kind === "started" || e.kind === "done"));
  if (agent === "orchestrator") return own.some((e) => e.kind === "done") ? "done" : own.length ? "running" : "pending";
  const last = own.at(-1);
  if (!last) return "pending";
  if (last.kind === "done") return "done";
  return status === "failed" ? "failed" : "running";
}

const MARKER: Record<StepState, string> = {
  pending: "border-2 border-rule bg-sheet",
  running: "marker-running bg-neel",
  done: "bg-ink",
  waiting: "bg-caution",
  failed: "bg-loss",
};

const STATE_TEXT: Record<StepState, string> = {
  pending: "Not started",
  running: "Working",
  done: "Done",
  waiting: "Needs you",
  failed: "Stopped",
};

export function Workflow({ detail }: { detail: RunDetail }) {
  return (
    <ol className="relative" aria-label="Research workflow">
      {STEPS.map((step, i) => {
        const state = stepState(step.agent, detail.events, detail.run.status);
        const isParallelSecond = step.agent === "news";
        return (
          <li key={step.agent} className={`relative flex gap-3 pb-4 ${isParallelSecond ? "pl-5" : ""}`}>
            {i < STEPS.length - 1 && (
              <span aria-hidden className={`absolute top-4 bottom-0 w-px bg-rule ${isParallelSecond ? "left-[25px]" : "left-[5px]"}`} />
            )}
            <span aria-hidden className={`relative mt-[5px] size-[11px] shrink-0 rounded-full ${MARKER[state]}`} />
            <div className="min-w-0">
              <div className={`text-sm font-medium ${state === "pending" ? "text-graphite" : "text-ink"}`}>{step.label}</div>
              <div className="text-xs text-graphite">
                {STATE_TEXT[state]}
                {step.parallelWith && state !== "pending" ? `, in parallel with ${AGENT_LABEL[step.parallelWith].toLowerCase()}` : ""}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const KIND_TONE: Record<ActivityEvent["kind"], string> = {
  started: "text-graphite",
  done: "text-ink",
  alert: "text-caution",
  review: "text-caution",
  decision: "text-neel",
  error: "text-loss",
};

export function ActivityLog({ events }: { events: ActivityEvent[] }) {
  return (
    <ol className="space-y-3" aria-label="Agent activity" aria-live="polite">
      {[...events].reverse().map((e) => (
        <li key={e.seq} className="grid grid-cols-[4.25rem_1fr] gap-2 text-sm">
          <time dateTime={e.at} className="pt-px text-xs leading-5 text-graphite tabular-nums">
            {formatTime(e.at)}
          </time>
          <div>
            <div className="text-xs leading-5 font-medium text-graphite">{AGENT_LABEL[e.agent]}</div>
            <div className={KIND_TONE[e.kind]}>{e.message}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}
