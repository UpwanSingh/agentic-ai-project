import type { Fact, RunDetail } from "@/lib/api";
import { formatDate, formatValue } from "@/lib/format";
import { Cites, CitedText } from "./Cite";

const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Growth and profitability", keys: ["revenue", "revenue_growth", "revenue_cagr_3y", "net_income", "net_income_growth", "operating_margin", "operating_margin_prev", "net_margin", "roe"] },
  { title: "Balance sheet and cash", keys: ["debt_to_equity", "net_debt", "net_debt_to_ebitda", "current_ratio", "interest_coverage", "free_cash_flow", "fcf_margin"] },
  { title: "Valuation and price", keys: ["market_cap", "pe", "pb", "ev_to_ebitda", "last_price", "return_1y", "volatility", "from_high", "max_drawdown"] },
];

function PriceChart({ series, currency }: { series: { date: string; close: number }[]; currency: string | null }) {
  if (series.length < 2) return null;
  const w = 640, h = 140, pad = 4;
  const values = series.map((p) => p.close);
  const min = Math.min(...values), max = Math.max(...values);
  const x = (i: number) => pad + (i / (series.length - 1)) * (w - pad * 2);
  const y = (v: number) => pad + (1 - (v - min) / (max - min || 1)) * (h - pad * 2);
  const d = series.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.close).toFixed(1)}`).join(" ");
  const up = values.at(-1)! >= values[0];
  const first = series[0], last = series.at(-1)!;
  return (
    <figure className="max-w-[640px]">
      <svg viewBox={`0 0 ${w} ${h}`} className="h-auto w-full" role="img" aria-label={`Share price from ${first.date} to ${last.date}`}>
        <line x1={pad} x2={w - pad} y1={y(values[0])} y2={y(values[0])} stroke="var(--color-rule)" strokeDasharray="3 4" />
        <path d={d} fill="none" stroke={up ? "var(--color-gain)" : "var(--color-loss)"} strokeWidth="1.75" strokeLinejoin="round" />
      </svg>
      <figcaption className="mt-1 flex justify-between text-xs text-graphite tabular-nums">
        <span>{formatDate(first.date)}, {formatValue(first.close, "price", currency)}</span>
        <span>{formatDate(last.date)}, {formatValue(last.close, "price", currency)}</span>
      </figcaption>
    </figure>
  );
}

function FactRow({ fact, currency }: { fact: Fact; currency: string | null }) {
  return (
    <tr id={`fact-${fact.id}`} className="border-b border-rule-soft align-top last:border-0">
      <td className="w-10 py-2 pr-3 text-xs leading-6 text-graphite">{fact.id}</td>
      <td className="py-2 pr-3">
        <div>{fact.label}</div>
        {fact.formula && <div className="text-xs text-graphite">{fact.formula}</div>}
      </td>
      <td className="py-2 pr-3 text-right font-medium whitespace-nowrap">{formatValue(fact.value, fact.unit, currency)}</td>
      <td className="hidden py-2 pr-3 text-graphite sm:table-cell">{fact.period}</td>
      <td className="py-2 text-right">
        <a href={fact.url} target="_blank" rel="noreferrer" className="text-xs text-graphite underline decoration-rule underline-offset-2 hover:text-neel" title={`${fact.source}, retrieved ${fact.retrieved_at}`}>
          {fact.basis === "reported" ? "Reported" : "Computed"}
        </a>
      </td>
    </tr>
  );
}

export function Financials({ financial }: { financial: NonNullable<RunDetail["financial"]> }) {
  const byKey = new Map(financial.facts.map((f) => [f.key, f]));
  return (
    <div className="space-y-6">
      <p className="prose-report"><CitedText text={financial.summary} /></p>
      <PriceChart series={financial.series} currency={financial.currency} />
      <div className="space-y-6">
        {GROUPS.map((g) => {
          const facts = g.keys.map((k) => byKey.get(k)).filter((f): f is Fact => Boolean(f));
          if (!facts.length) return null;
          return (
            <div key={g.title}>
              <h4 className="mb-1 text-sm font-semibold">{g.title}</h4>
              <table className="w-full text-sm tabular-nums">
                <tbody>
                  {facts.map((f) => <FactRow key={f.id} fact={f} currency={financial.currency} />)}
                </tbody>
              </table>
            </div>
          );
        })}
      </div>
    </div>
  );
}

const SEVERITY: Record<string, string> = {
  high: "bg-loss-wash text-loss",
  medium: "bg-caution-wash text-caution",
  low: "bg-rule-soft text-graphite",
};

export function Risks({ risk }: { risk: NonNullable<RunDetail["risk"]> }) {
  return (
    <div className="space-y-5">
      <p className="prose-report"><CitedText text={risk.summary} /></p>
      {risk.items.length > 0 && (
        <ul className="divide-y divide-rule-soft">
          {risk.items.map((r) => (
            <li key={r.id} id={`risk-${r.id}`} className="grid grid-cols-[2.25rem_1fr] gap-2 py-3">
              <span className="text-xs leading-6 text-graphite">{r.id}</span>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{r.title}</span>
                  <span className={`rounded px-1.5 text-xs leading-5 font-medium ${SEVERITY[r.severity]}`}>{r.severity} severity</span>
                  <span className="text-xs text-graphite">{r.category}</span>
                </div>
                <p className="mt-0.5 text-sm text-graphite">
                  {r.detail} <Cites ids={r.evidence} />
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      {risk.challenges.length > 0 && (
        <div>
          <h4 className="mb-2 text-sm font-semibold">Challenges to the optimistic reading</h4>
          <ul className="prose-report list-disc space-y-1.5 pl-5 marker:text-graphite">
            {risk.challenges.map((c, i) => (
              <li key={i}>{c.text} <Cites ids={c.evidence} /></li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

const TONE_DOT: Record<string, string> = { positive: "bg-gain", negative: "bg-loss", neutral: "bg-graphite/40" };

export function News({ news }: { news: NonNullable<RunDetail["news"]> }) {
  const { tone } = news;
  return (
    <div className="space-y-5">
      <p className="prose-report"><CitedText text={news.summary} /></p>
      <p className="text-sm text-graphite">
        Searched for &ldquo;{news.query}&rdquo; over the last {news.days} days.{" "}
        <span className="text-gain">{tone.positive} positive</span>, <span className="text-loss">{tone.negative} negative</span>,{" "}
        {tone.neutral} neutral.
        {news.themes.length > 0 && <> Recurring themes: {news.themes.join(", ")}.</>}
      </p>
      <ul className="divide-y divide-rule-soft">
        {news.items.map((n) => (
          <li key={n.id} id={`news-${n.id}`} className="grid grid-cols-[2.25rem_1fr] gap-2 py-2.5">
            <span className="text-xs leading-6 text-graphite">{n.id}</span>
            <div className="flex gap-2.5">
              <span aria-label={`${n.sentiment} tone`} className={`mt-2 size-2 shrink-0 rounded-full ${TONE_DOT[n.sentiment]}`} />
              <div>
                <a href={n.url} target="_blank" rel="noreferrer" className="font-medium hover:text-neel hover:underline">
                  {n.title}
                </a>
                <div className="text-xs text-graphite">
                  {n.publisher}
                  {n.published && `, ${formatDate(n.published)}`}
                </div>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
