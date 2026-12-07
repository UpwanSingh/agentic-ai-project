import type { RunDetail, Signal } from "@/lib/api";
import { AGENT_LABEL } from "@/lib/format";
import { Cites, CitedText } from "./Cite";

type ThesisData = NonNullable<RunDetail["thesis"]>;

/** Supporting points pull left, cautionary points pull right, from a shared centre. */
export function EvidenceBalance({ balance }: { balance: ThesisData["balance"] }) {
  const max = Math.max(balance.bull, balance.bear, 1);
  return (
    <figure className="max-w-[640px]" aria-label={`${balance.bull} supporting points, ${balance.bear} cautionary points`}>
      <div className="flex justify-between text-sm">
        <span><span className="font-semibold text-gain">{balance.bull}</span> supporting</span>
        <span><span className="font-semibold text-loss">{balance.bear}</span> cautionary</span>
      </div>
      <div className="relative mt-2 grid h-3 grid-cols-2">
        <div className="flex justify-end rounded-l-sm bg-rule-soft">
          <div className="h-full rounded-l-sm bg-gain" style={{ width: `${(balance.bull / max) * 100}%` }} />
        </div>
        <div className="flex rounded-r-sm bg-rule-soft">
          <div className="h-full rounded-r-sm bg-loss" style={{ width: `${(balance.bear / max) * 100}%` }} />
        </div>
        <span aria-hidden className="absolute -top-1 -bottom-1 left-1/2 w-0.5 -translate-x-1/2 bg-ink" />
      </div>
      {balance.neutral > 0 && (
        <figcaption className="mt-2 text-sm text-graphite">
          {balance.neutral} {balance.neutral === 1 ? "point reads" : "points read"} as mixed.
        </figcaption>
      )}
    </figure>
  );
}

export function Disagreements({ conflicts }: { conflicts: ThesisData["conflicts"] }) {
  if (!conflicts.length) {
    return (
      <p className="text-graphite">
        The agents did not contradict each other on any of the checks. That is worth noting, not a reason to skip the risks.
      </p>
    );
  }
  return (
    <div className="space-y-6">
      {conflicts.map((c) => (
        <article key={c.title}>
          <h4 className="mb-2.5 font-semibold">{c.title}</h4>
          <div className="grid overflow-hidden rounded-[10px] border border-rule bg-sheet sm:grid-cols-2">
            {[c.a, c.b].map((side, i) => (
              <div
                key={i}
                className={`p-4 sm:p-5 ${i === 0 ? "border-b border-rule sm:border-r-2 sm:border-b-0 sm:border-r-ink" : "sm:text-right"}`}
              >
                <div className="text-sm text-graphite">{AGENT_LABEL[side.agent]}</div>
                <p className="prose-report mt-1 text-ink sm:ml-auto">
                  {side.claim} <Cites ids={side.evidence} />
                </p>
              </div>
            ))}
          </div>
        </article>
      ))}
    </div>
  );
}

function SignalList({ signals, tone }: { signals: Signal[]; tone: "gain" | "loss" | "graphite" }) {
  const bar = { gain: "bg-gain", loss: "bg-loss", graphite: "bg-graphite/50" }[tone];
  return (
    <ul className="space-y-3">
      {signals.map((s, i) => (
        <li key={i} className="flex gap-3">
          <span aria-hidden className={`mt-2 h-3.5 w-[3px] shrink-0 rounded-full ${bar}`} />
          <span className="prose-report">
            {s.text} <Cites ids={s.evidence} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Thesis({ thesis }: { thesis: ThesisData }) {
  const by = (stance: Signal["stance"]) => thesis.signals.filter((s) => s.stance === stance);
  return (
    <div className="space-y-10">
      <div className="space-y-6">
        <p className="prose-report text-lg"><CitedText text={thesis.summary} /></p>
        <EvidenceBalance balance={thesis.balance} />
      </div>

      <section aria-labelledby="disagree">
        <h3 id="disagree" className="mb-4 text-lg font-semibold">Where the agents disagree</h3>
        <Disagreements conflicts={thesis.conflicts} />
      </section>

      <div className="grid gap-8 md:grid-cols-2">
        <section aria-labelledby="bull">
          <h3 id="bull" className="mb-3 text-lg font-semibold">Bull case</h3>
          {by("bull").length ? <SignalList signals={by("bull")} tone="gain" /> : <p className="text-graphite">No supporting points met the thresholds.</p>}
        </section>
        <section aria-labelledby="bear">
          <h3 id="bear" className="mb-3 text-lg font-semibold">Bear case</h3>
          {by("bear").length ? <SignalList signals={by("bear")} tone="loss" /> : <p className="text-graphite">No cautionary points met the thresholds.</p>}
        </section>
      </div>

      {by("neutral").length > 0 && (
        <section aria-labelledby="mixed">
          <h3 id="mixed" className="mb-3 text-lg font-semibold">Mixed signals</h3>
          <SignalList signals={by("neutral")} tone="graphite" />
        </section>
      )}

      {thesis.questions.length > 0 && (
        <section aria-labelledby="questions">
          <h3 id="questions" className="mb-3 text-lg font-semibold">Questions to look into next</h3>
          <ul className="prose-report list-disc space-y-2 pl-5 marker:text-graphite">
            {thesis.questions.map((q) => <li key={q}><CitedText text={q} /></li>)}
          </ul>
        </section>
      )}
    </div>
  );
}
