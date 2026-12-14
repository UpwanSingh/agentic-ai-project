"use client";

import { useState } from "react";
import type { Fact, RunDetail } from "@/lib/api";
import { formatDate, formatValue } from "@/lib/format";
import { Cites, CitedText, CitedTextWithEvidence } from "./Cite";

/** Evidence-level decisions an analyst makes during review. */
export interface ReviewDraft {
  flags: Record<string, string>;
  excluded: string[];
  toggleFlag: (id: string, note?: string) => void;
  setFlagNote: (id: string, note: string) => void;
  toggleExcluded: (id: string) => void;
}

const GROUPS: { title: string; keys: [string, string][] }[] = [
  {
    title: "Growth and profitability",
    keys: [
      ["revenue", "Revenue"], ["revenue_growth", "Revenue growth, year on year"], ["revenue_cagr_3y", "Revenue growth, 3-year compound"],
      ["net_income", "Net profit"], ["net_income_growth", "Net profit growth, year on year"], ["operating_margin", "Operating margin"],
      ["operating_margin_prev", "Operating margin, prior year"], ["net_margin", "Net margin"], ["roe", "Return on equity"],
    ],
  },
  {
    title: "Balance sheet and cash",
    keys: [
      ["debt_to_equity", "Debt to equity"], ["net_debt", "Net debt"], ["net_debt_to_ebitda", "Net debt to EBITDA"],
      ["current_ratio", "Current ratio"], ["interest_coverage", "Interest coverage"], ["free_cash_flow", "Free cash flow"],
      ["fcf_margin", "Free cash flow margin"],
    ],
  },
  {
    title: "Valuation and price",
    keys: [
      ["market_cap", "Market capitalisation"], ["pe", "Price to earnings"], ["pb", "Price to book"], ["ev_to_ebitda", "EV to EBITDA"],
      ["last_price", "Last close"], ["return_1y", "Price return, 1 year"], ["volatility", "Volatility, annualised"],
      ["from_high", "Distance from 52-week high"], ["max_drawdown", "Largest fall from a peak, 1 year"],
    ],
  },
];

const LENDER_KEYS = new Set(["debt_to_equity", "net_debt", "net_debt_to_ebitda", "current_ratio", "interest_coverage", "free_cash_flow", "fcf_margin", "ev_to_ebitda", "operating_margin", "operating_margin_prev"]);

// ---------------------------------------------------------------- price chart

function PriceChart({ series, currency }: { series: { date: string; close: number }[]; currency: string | null }) {
  const [hover, setHover] = useState<number | null>(null);
  if (series.length < 2) return null;
  const w = 720, h = 190, padX = 4, padY = 24;
  const values = series.map((p) => p.close);
  const min = Math.min(...values), max = Math.max(...values);
  const iMax = values.indexOf(max), iMin = values.indexOf(min);
  const x = (i: number) => padX + (i / (series.length - 1)) * (w - padX * 2);
  const y = (v: number) => padY + (1 - (v - min) / (max - min || 1)) * (h - padY * 2);
  const d = series.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.close).toFixed(1)}`).join(" ");
  const up = values.at(-1)! >= values[0];
  const stroke = up ? "var(--color-gain)" : "var(--color-loss)";
  const focus = hover ?? series.length - 1;
  const point = series[focus];
  const change = point.close / values[0] - 1;

  function fromPointer(e: React.PointerEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = (e.clientX - rect.left) / rect.width;
    setHover(Math.max(0, Math.min(series.length - 1, Math.round(ratio * (series.length - 1)))));
  }
  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowLeft") setHover(Math.max(0, focus - 1));
    else if (e.key === "ArrowRight") setHover(Math.min(series.length - 1, focus + 1));
    else if (e.key === "Home") setHover(0);
    else if (e.key === "End") setHover(series.length - 1);
    else return;
    e.preventDefault();
  }

  return (
    <figure className="max-w-[720px]">
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm" aria-live="polite">
        <span className="text-lg font-semibold">{formatValue(point.close, "price", currency)}</span>
        <span className={change >= 0 ? "text-gain" : "text-loss"}>
          {change >= 0 ? "+" : ""}{(change * 100).toFixed(1)}% since {formatDate(series[0].date, true)}
        </span>
        <span className="text-graphite">{formatDate(point.date, true)}</span>
      </div>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="mt-2 h-auto w-full touch-none rounded-sm focus-visible:outline-2 focus-visible:outline-neel"
        role="img"
        tabIndex={0}
        aria-label={`Share price over the past year, from ${formatValue(values[0], "price", currency)} to ${formatValue(values.at(-1)!, "price", currency)}. Use arrow keys to read values.`}
        onPointerMove={fromPointer}
        onPointerLeave={() => setHover(null)}
        onKeyDown={onKey}
        onBlur={() => setHover(null)}
      >
        <line x1={padX} x2={w - padX} y1={y(values[0])} y2={y(values[0])} stroke="var(--color-rule)" strokeDasharray="3 4" />
        <path d={d} fill="none" stroke={stroke} strokeWidth="1.75" strokeLinejoin="round" />
        {[{ i: iMax, label: "52-week high", above: true }, { i: iMin, label: "52-week low", above: false }].map((m) => (
          <g key={m.label}>
            <circle cx={x(m.i)} cy={y(values[m.i])} r="3" fill="var(--color-sheet)" stroke="var(--color-ink)" strokeWidth="1.25" />
            <text
              x={Math.min(Math.max(x(m.i), 60), w - 60)}
              y={y(values[m.i]) + (m.above ? -7 : 16)}
              textAnchor="middle"
              className="fill-graphite text-[11px]"
            >
              {m.label} {formatValue(values[m.i], "price", currency)}
            </text>
          </g>
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={0} y2={h} stroke="var(--color-ink)" strokeOpacity="0.25" />
            <circle cx={x(hover)} cy={y(series[hover].close)} r="3.5" fill={stroke} />
          </g>
        )}
      </svg>
    </figure>
  );
}

// ---------------------------------------------------------------- multi-year trend

function TrendTable({ financial }: { financial: NonNullable<RunDetail["financial"]> }) {
  const years = [...financial.years].reverse();
  if (years.length < 2) return null;
  const rows: { label: string; key: keyof (typeof years)[number]; unit: Fact["unit"] }[] = [
    { label: "Revenue", key: "revenue", unit: "currency" },
    { label: "Net profit", key: "net_income", unit: "currency" },
    { label: "Operating margin", key: "operating_margin", unit: "pct" },
    { label: "Net margin", key: "net_margin", unit: "pct" },
    { label: "Free cash flow", key: "free_cash_flow", unit: "currency" },
  ];
  const visibleRows = rows.filter(
    (r) => years.some((y) => y[r.key] !== null) && !(financial.lender && (r.key === "operating_margin" || r.key === "free_cash_flow")),
  );
  // A jump of this size between adjacent years usually means a demerger, merger or restatement, not growth.
  const revenues = years.map((y) => y.revenue);
  const breakAt = revenues.findIndex((v, i) => i > 0 && v && revenues[i - 1] && (v / revenues[i - 1]! > 2.5 || v / revenues[i - 1]! < 0.4));
  return (
    <div className="overflow-x-auto">
      {breakAt > 0 && (
        <p role="note" className="mb-3 rounded-md border border-caution/30 bg-caution-wash px-3 py-2 text-sm text-caution">
          Revenue moves from {formatValue(revenues[breakAt - 1], "currency", financial.currency)} in {years[breakAt - 1].label} to{" "}
          {formatValue(revenues[breakAt], "currency", financial.currency)} in {years[breakAt].label}. A change this large usually
          reflects a demerger, merger or restatement, so year-on-year comparisons across it may not be like for like.
        </p>
      )}
      <table className="w-full min-w-[520px] text-sm">
        <caption className="mb-1 text-left text-sm font-semibold">Four-year trend</caption>
        <thead>
          <tr className="border-b border-rule text-graphite">
            <th scope="col" className="py-2 pr-3 text-left font-medium"><span className="sr-only">Measure</span></th>
            {years.map((y) => <th key={y.label} scope="col" className="py-2 pl-3 text-right font-medium">{y.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {visibleRows.map((r) => {
            const vals = years.map((y) => y[r.key] as number | null);
            const peak = Math.max(...vals.map((v) => Math.abs(v ?? 0)), 1e-9);
            return (
              <tr key={r.key} className="border-b border-rule-soft last:border-0">
                <th scope="row" className="py-2 pr-3 text-left font-normal">{r.label}</th>
                {vals.map((v, i) => (
                  <td key={i} className="py-2 pl-3 text-right align-bottom">
                    <span className="block whitespace-nowrap">{formatValue(v, r.unit, financial.currency)}</span>
                    {v !== null && (
                      <span
                        aria-hidden
                        className={`mt-1 ml-auto block h-[3px] rounded-full ${v < 0 ? "bg-loss/70" : "bg-graphite/35"}`}
                        style={{ width: `${Math.max((Math.abs(v) / peak) * 100, 2)}%` }}
                      />
                    )}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- figures

export function FactRow({ fact, currency, draft }: { fact: Fact; currency: string | null; draft?: ReviewDraft }) {
  const flagged = draft ? fact.id in draft.flags : false;
  return (
    <>
      <tr id={`fact-${fact.id}`} className={`border-b border-rule-soft align-top last:border-0 ${flagged ? "bg-caution-wash/60" : ""}`}>
        <td className="w-10 py-2 pr-3 pl-1 text-xs leading-6 text-graphite">{fact.id}</td>
        <td className="py-2 pr-3">
          <div>{fact.label}</div>
          {fact.formula && <div className="text-xs text-graphite">{fact.formula}</div>}
        </td>
        <td className="py-2 pr-3 text-right font-medium whitespace-nowrap">{formatValue(fact.value, fact.unit, currency)}</td>
        <td className="hidden py-2 pr-3 text-graphite sm:table-cell">{fact.period}</td>
        <td className="py-2 pr-1 text-right whitespace-nowrap">
          {draft ? (
            <button
              type="button"
              onClick={() => draft.toggleFlag(fact.id)}
              aria-pressed={flagged}
              className={`rounded px-2 py-0.5 text-xs font-medium ${flagged ? "bg-caution text-white" : "text-graphite hover:bg-rule-soft hover:text-ink"}`}
            >
              {flagged ? "Flagged" : "Flag"}
            </button>
          ) : (
            <a href={fact.url} target="_blank" rel="noreferrer" className="text-xs text-graphite underline decoration-rule underline-offset-2 hover:text-neel" title={`${fact.source}, retrieved ${fact.retrieved_at}`}>
              {fact.basis === "reported" ? "Reported" : "Computed"}
            </a>
          )}
        </td>
      </tr>
      {draft && flagged && (
        <tr className="bg-caution-wash/60">
          <td />
          <td colSpan={4} className="pr-1 pb-2.5">
            <label className="sr-only" htmlFor={`flag-${fact.id}`}>Why is {fact.id} unreliable?</label>
            <input
              id={`flag-${fact.id}`}
              autoFocus
              value={draft.flags[fact.id]}
              onChange={(e) => draft.setFlagNote(fact.id, e.target.value)}
              maxLength={300}
              placeholder="Why is this figure unreliable? For example: includes a one-off gain"
              className="w-full rounded-md border border-caution/40 bg-sheet px-2.5 py-1.5 text-sm placeholder:text-graphite/60 focus:border-caution focus:outline-none"
            />
          </td>
        </tr>
      )}
    </>
  );
}

export function Financials({ financial, draft }: { financial: NonNullable<RunDetail["financial"]>; draft?: ReviewDraft }) {
  const byKey = new Map(financial.facts.map((f) => [f.key, f]));
  const expected = GROUPS.flatMap((g) => g.keys);
  const missing = expected.filter(([k]) => !byKey.has(k) && !(financial.lender && LENDER_KEYS.has(k)));
  const skipped = financial.lender ? expected.filter(([k]) => LENDER_KEYS.has(k)).length : 0;
  return (
    <div className="space-y-8">
      <p className="prose-report"><CitedText text={financial.summary} /></p>
      <PriceChart series={financial.series} currency={financial.currency} />
      <TrendTable financial={financial} />

      <div className="space-y-6">
        <p className="text-sm text-graphite">
          <span className="font-medium text-ink">{financial.facts.length} of {expected.length - skipped} figures available.</span>
          {missing.length > 0 && <> Not available for this company: {missing.map(([, l]) => l.toLowerCase()).join("; ")}.</>}
          {financial.lender && <> Leverage, liquidity and cash-flow measures are left out because they do not describe a lender meaningfully.</>}
          {draft && <> Flag any figure you do not trust; thesis points that rely on it will be left out.</>}
        </p>
        {GROUPS.map((g) => {
          const facts = g.keys.map(([k]) => byKey.get(k)).filter((f): f is Fact => Boolean(f));
          if (!facts.length) return null;
          return (
            <div key={g.title}>
              <h4 className="mb-1 text-sm font-semibold">{g.title}</h4>
              <table className="w-full text-sm">
                <tbody>
                  {facts.map((f) => <FactRow key={f.id} fact={f} currency={financial.currency} draft={draft} />)}
                </tbody>
              </table>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- risks and news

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
              <li key={i}><CitedTextWithEvidence text={c.text} evidence={c.evidence} /></li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

const TONE_DOT: Record<string, string> = { positive: "bg-gain", negative: "bg-loss", neutral: "bg-graphite/40" };

export function News({ news, draft }: { news: NonNullable<RunDetail["news"]>; draft?: ReviewDraft }) {
  const { tone } = news;
  const excludedNow = new Set(draft ? draft.excluded : news.items.filter((n) => n.excluded).map((n) => n.id));
  return (
    <div className="space-y-5">
      <p className="prose-report"><CitedText text={news.summary} /></p>
      <p className="text-sm text-graphite">
        Searched for &ldquo;{news.query}&rdquo; over the last {news.days} days.{" "}
        <span className="text-gain">{tone.positive} positive</span>, <span className="text-loss">{tone.negative} negative</span>,{" "}
        {tone.neutral} neutral{!draft && excludedNow.size > 0 ? `, after you excluded ${excludedNow.size}` : ""}.
        {news.themes.length > 0 && <> Recurring themes: {news.themes.join(", ")}.</>}
        {draft && <> Exclude headlines that are off-topic or duplicated; tone and risks are recomputed when you approve.</>}
      </p>
      <ul className="divide-y divide-rule-soft">
        {news.items.map((n) => {
          const out = excludedNow.has(n.id);
          return (
            <li key={n.id} id={`news-${n.id}`} className="grid grid-cols-[2.25rem_1fr_auto] items-start gap-2 py-2.5">
              <span className="text-xs leading-6 text-graphite">{n.id}</span>
              <div className={`flex gap-2.5 ${out ? "opacity-50" : ""}`}>
                <span aria-label={`${n.sentiment} tone`} className={`mt-2 size-2 shrink-0 rounded-full ${TONE_DOT[n.sentiment]}`} />
                <div>
                  <a href={n.url} target="_blank" rel="noreferrer" className={`font-medium hover:text-neel hover:underline ${out ? "line-through decoration-graphite/60" : ""}`}>
                    {n.title}
                  </a>
                  <div className="text-xs text-graphite">
                    {n.publisher}
                    {n.published && `, ${formatDate(n.published)}`}
                    {out && !draft && ", excluded by you"}
                  </div>
                </div>
              </div>
              {draft && (
                <button
                  type="button"
                  onClick={() => draft.toggleExcluded(n.id)}
                  aria-pressed={out}
                  aria-label={`${out ? "Include" : "Exclude"} headline ${n.id}`}
                  className={`rounded px-2 py-0.5 text-xs font-medium ${out ? "bg-ink text-white" : "text-graphite hover:bg-rule-soft hover:text-ink"}`}
                >
                  {out ? "Excluded" : "Exclude"}
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- sources

export function Sources({ detail }: { detail: RunDetail }) {
  // Group figures by the Yahoo Finance page they were derived from.
  const PAGE: Record<string, string> = {
    financials: "Annual income statement",
    "balance-sheet": "Annual balance sheet",
    "cash-flow": "Annual cash-flow statement",
    history: "Daily prices, dividend and split adjusted",
  };
  const groups = new Map<string, { url: string; ids: string[]; retrieved: string }>();
  for (const f of [...(detail.financial?.facts ?? []), ...(detail.trend?.facts ?? [])]) {
    const page = f.url.split("/").filter(Boolean).at(-1) ?? "";
    const label = `Yahoo Finance, ${PAGE[page] ?? "quote and market capitalisation"}`;
    const g = groups.get(label) ?? { url: f.url, ids: [], retrieved: f.retrieved_at };
    g.ids.push(f.id);
    groups.set(label, g);
  }
  const publishers = new Map<string, number>();
  for (const n of detail.news?.items ?? []) publishers.set(n.publisher, (publishers.get(n.publisher) ?? 0) + 1);
  return (
    <div className="grid gap-8 md:grid-cols-2">
      <div>
        <h3 className="mb-2 text-sm font-semibold">Financial data</h3>
        <ul className="space-y-2.5 text-sm">
          {[...groups].map(([source, g]) => (
            <li key={source}>
              <a href={g.url} target="_blank" rel="noreferrer" className="font-medium hover:text-neel hover:underline">{source}</a>
              <div className="text-xs text-graphite">
                Used for {g.ids.join(", ")}; retrieved {formatDate(g.retrieved)}
              </div>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold">News publishers</h3>
        <p className="text-sm text-graphite">
          {[...publishers].map(([p, c]) => `${p}${c > 1 ? ` (${c})` : ""}`).join(", ") || "None"}.
        </p>
        <p className="mt-2 text-xs text-graphite">
          Collected through Google News and Yahoo Finance. Tone is classified from headlines only, not full articles.
        </p>
      </div>
    </div>
  );
}
