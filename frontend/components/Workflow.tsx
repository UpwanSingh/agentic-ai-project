import type { ActivityEvent, AgentName, RunDetail } from "@/lib/api";
import { AGENT_LABEL, formatTime } from "@/lib/format";

type StepState = "pending" | "running" | "done" | "waiting" | "failed" | "skipped";

// financial, news and trend run at the same time; the second and third are indented under the first.
const STEPS: { agent: AgentName; label: string; parallel?: "first" | "next" }[] = [
  { agent: "orchestrator", label: "Plan the research" },
  { agent: "financial", label: "Financial analyst", parallel: "first" },
  { agent: "news", label: "News and sentiment", parallel: "next" },
  { agent: "trend", label: "Technical trend", parallel: "next" },
  { agent: "risk", label: "Risk reviewer" },
  { agent: "human", label: "Your review" },
  { agent: "thesis", label: "Thesis and report" },
];

/** Seconds from the agent's most recent start to its following finish (or to now, while running). */
function duration(agent: AgentName, events: ActivityEvent[], now: number): number | null {
  const own = events.filter((e) => e.agent === agent && (e.kind === "started" || e.kind === "done"));
  const lastStart = own.findLast((e) => e.kind === "started");
  if (!lastStart) return null;
  const end = own.find((e) => e.kind === "done" && e.seq > lastStart.seq);
  return ((end ? Date.parse(end.at) : now) - Date.parse(lastStart.at)) / 1000;
}

function fmtSeconds(s: number) {
  return s < 1 ? "under a second" : s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`;
}

function stepState(agent: AgentName, events: ActivityEvent[], status: RunDetail["run"]["status"]): StepState {
  if (agent === "human") {
    if (status === "awaiting_review") return "waiting";
    return events.some((e) => e.agent === "human" && e.kind === "decision") ? "done" : "pending";
  }
  const own = events.filter((e) => e.agent === agent && (e.kind === "started" || e.kind === "done"));
  if (agent === "orchestrator") return own.some((e) => e.kind === "done") ? "done" : own.length ? "running" : "pending";
  const last = own.at(-1);
  // Runs made before the trend agent existed never had this step.
  if (!last && agent === "trend" && status !== "queued" && status !== "running") return "skipped";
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
  skipped: "border-2 border-dashed border-rule bg-sheet",
};

const STATE_TEXT: Record<StepState, string> = {
  pending: "Not started",
  running: "Working",
  done: "Done",
  waiting: "Needs you",
  failed: "Stopped",
  skipped: "Not part of this run",
};

export function Workflow({ detail, now }: { detail: RunDetail; now: number }) {
  return (
    <ol className="relative" aria-label="Research workflow">
      {STEPS.map((step, i) => {
        const state = stepState(step.agent, detail.events, detail.run.status);
        const secs = step.agent === "human" || state === "skipped" ? null : duration(step.agent, detail.events, now);
        const timing = secs === null ? "" : state === "running" ? `, ${fmtSeconds(secs)} so far` : state === "done" ? ` in ${fmtSeconds(secs)}` : "";
        const isParallelSecond = step.parallel === "next";
        return (
          <li key={step.agent} className={`relative flex gap-3 pb-4 ${isParallelSecond ? "pl-5" : ""}`}>
            {i < STEPS.length - 1 && (
              <span aria-hidden className={`absolute top-4 bottom-0 w-px bg-rule ${isParallelSecond ? "left-[25px]" : "left-[5px]"}`} />
            )}
            <span aria-hidden className={`relative mt-[5px] size-[11px] shrink-0 rounded-full ${MARKER[state]}`} />
            <div className="min-w-0">
              <div className={`text-sm font-medium ${state === "pending" || state === "skipped" ? "text-graphite" : "text-ink"}`}>{step.label}</div>
              <div className="text-xs text-graphite">
                {STATE_TEXT[state]}
                {timing}
                {step.parallel && state !== "pending" && state !== "skipped" ? ", in parallel with the other analysts" : ""}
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
          <time dateTime={e.at} className="pt-px text-xs leading-5 text-graphite">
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
