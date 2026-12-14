"use client";

import { useState } from "react";
import type { Trend } from "@/lib/api";
import { formatDate, formatValue } from "@/lib/format";
import { CitedText } from "./Cite";
import { FactRow, type ReviewDraft } from "./Findings";

const READING_TONE: Record<string, string> = {
  uptrend: "bg-gain-wash text-gain",
  downtrend: "bg-loss-wash text-loss",
  sideways: "bg-rule-soft text-ink",
};

const STATUS_TEXT: Record<Trend["status"], string> = {
  ok: "Complete data",
  partial: "Partial data",
  unavailable: "Unavailable",
};

function reading(trend: Trend): string {
  if (!trend.label) return "No reading";
  if (trend.label === "sideways") return "Sideways, no clear direction";
  return `${trend.strength === "weak" ? "Weak" : trend.strength === "strong" ? "Strong" : "Moderate"} ${trend.label}`;
}

// ---------------------------------------------------------------- chart

const DAY = 86_400_000;

/** Six months of closes on a calendar-time axis, so missing stretches show as empty space, never as a joined line. */
function TrendChart({ trend }: { trend: Trend }) {
  const [hover, setHover] = useState<number | null>(null);
  const series = trend.series;
  if (series.length < 2) return null;
  const w = 720, h = 200, padX = 4, padY = 18;
  const t = series.map((p) => Date.parse(p.date));
  const t0 = t[0], t1 = t.at(-1)!;
  const all = series.flatMap((p) => [p.close, p.sma_20, p.sma_50]).filter((v): v is number => v !== null);
  const min = Math.min(...all), max = Math.max(...all);
  const x = (ms: number) => padX + ((ms - t0) / (t1 - t0 || 1)) * (w - padX * 2);
  const y = (v: number) => padY + (1 - (v - min) / (max - min || 1)) * (h - padY * 2);
  const gapStarts = new Set(trend.gaps.map((g) => g.after));

  // A new subpath starts after every reported gap and wherever an average is not yet defined.
  const path = (key: "close" | "sma_20" | "sma_50") => {
    let d = "", pen = false;
    series.forEach((p, i) => {
      const v = p[key];
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? "L" : "M"}${x(t[i]).toFixed(1)},${y(v).toFixed(1)}`;
      pen = !gapStarts.has(p.date);
    });
    return d;
  };

  const focus = hover ?? series.length - 1;
  const p = series[focus];
  const cur = trend.currency;

  function fromPointer(e: React.PointerEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const ms = t0 + ((e.clientX - rect.left) / rect.width) * (t1 - t0);
    let best = 0;
    t.forEach((v, i) => {
      if (Math.abs(v - ms) < Math.abs(t[best] - ms)) best = i;
    });
    setHover(best);
  }
  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowLeft") setHover(Math.max(0, focus - 1));
    else if (e.key === "ArrowRight") setHover(Math.min(series.length - 1, focus + 1));
    else return;
    e.preventDefault();
  }

  return (
    <figure className="max-w-[720px]">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm" aria-live="polite">
        <span className="text-graphite">{formatDate(p.date, true)}</span>
        <span>Close <span className="font-semibold">{formatValue(p.close, "price", cur)}</span></span>
        <span className="text-graphite">20-day {p.sma_20 === null ? "not yet defined" : formatValue(p.sma_20, "price", cur)}</span>
        <span className="text-graphite">50-day {p.sma_50 === null ? "not yet defined" : formatValue(p.sma_50, "price", cur)}</span>
      </div>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="mt-2 h-auto w-full touch-none rounded-sm focus-visible:outline-2 focus-visible:outline-neel"
        role="img"
        tabIndex={0}
        aria-label={`Daily closes from ${formatDate(series[0].date, true)} to ${formatDate(series.at(-1)!.date, true)} with 20-day and 50-day averages${trend.gaps.length ? `, with ${trend.gaps.length} gap${trend.gaps.length === 1 ? "" : "s"} left blank` : ""}. Use arrow keys to read values.`}
        onPointerMove={fromPointer}
        onPointerLeave={() => setHover(null)}
        onKeyDown={onKey}
        onBlur={() => setHover(null)}
      >
        {trend.gaps.map((g) => {
          const a = x(Date.parse(g.after) + DAY / 2), b = x(Date.parse(g.before) - DAY / 2);
          return (
            <g key={g.after}>
              <rect x={a} y={0} width={Math.max(b - a, 2)} height={h} fill="var(--color-caution-wash)" />
              <text x={(a + b) / 2} y={12} textAnchor="middle" className="fill-caution text-[10px]">no data</text>
            </g>
          );
        })}
        <path d={path("sma_50")} fill="none" stroke="var(--color-neel)" strokeOpacity="0.55" strokeWidth="1.5" />
        <path d={path("sma_20")} fill="none" stroke="var(--color-graphite)" strokeOpacity="0.6" strokeWidth="1.25" strokeDasharray="4 3" />
        <path d={path("close")} fill="none" stroke="var(--color-ink)" strokeWidth="1.75" strokeLinejoin="round" />
        {hover !== null && (
          <g>
            <line x1={x(t[hover])} x2={x(t[hover])} y1={0} y2={h} stroke="var(--color-ink)" strokeOpacity="0.25" />
            <circle cx={x(t[hover])} cy={y(p.close)} r="3.5" fill="var(--color-ink)" />
          </g>
        )}
      </svg>
      <figcaption className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-graphite">
        <span className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 bg-ink" />Daily close</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="h-0 w-4 border-t-[1.5px] border-dashed border-graphite/70" />20-day average</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 bg-neel/55" />50-day average</span>
        {trend.gaps.length > 0 && (
          <span className="flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-4 bg-caution-wash" />No closes from the provider</span>
        )}
      </figcaption>
    </figure>
  );
}

// ---------------------------------------------------------------- section

export function TrendSection({ trend, draft }: { trend: Trend; draft?: ReviewDraft }) {
  if (trend.status === "unavailable") {
    return (
      <div className="max-w-[70ch] space-y-2 rounded-[10px] border border-rule bg-sheet px-5 py-4">
        <p className="font-medium">No trend reading for this run</p>
        <p className="text-sm text-graphite">
          {trend.reason ? `${trend.reason[0].toUpperCase()}${trend.reason.slice(1)}.` : "The price history could not be analysed."}{" "}
          No figures were estimated in its place, and the thesis and risks below do not use a price trend.
        </p>
        {Object.keys(trend.rejected).length > 0 && (
          <p className="text-sm text-graphite">
            Dropped as malformed: {Object.entries(trend.rejected).map(([why, n]) => `${why} (${n})`).join("; ")}.
          </p>
        )}
      </div>
    );
  }

  const w = trend.window!;
  const weak = trend.strength === "weak" || trend.label === "sideways";
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded px-2 py-0.5 text-sm font-medium ${weak ? READING_TONE.sideways : READING_TONE[trend.label ?? "sideways"]}`}>
          {reading(trend)}
        </span>
        <span className={`rounded px-2 py-0.5 text-xs font-medium ${trend.status === "partial" ? "bg-caution-wash text-caution" : "bg-rule-soft text-graphite"}`}>
          {STATUS_TEXT[trend.status]}
        </span>
        <span className="text-xs text-graphite">
          {w.sessions} daily closes, {formatDate(w.start, true)} to {formatDate(w.end, true)}; closes on {Math.round(w.coverage * 100)}% of weekdays
        </span>
      </div>

      <div>
        <p className="prose-report"><CitedText text={trend.summary} /></p>
        <p className="mt-1 text-xs text-graphite">
          {trend.summary_by === "model"
            ? "Written by the model, then checked: the IDs and numbers it quotes match the figures below."
            : "Written from the stated rules."}{" "}
          The reading describes past prices only and is not a forecast.
        </p>
      </div>

      {trend.status === "partial" && (
        <div role="note" className="max-w-[70ch] rounded-md border border-caution/30 bg-caution-wash px-3.5 py-2.5 text-sm text-caution">
          <p className="font-medium">This reading uses incomplete price data</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {trend.notes.map((n) => <li key={n}>{n}</li>)}
            {trend.gaps.map((g) => (
              <li key={g.after}>
                No closes between {formatDate(g.after, true)} and {formatDate(g.before, true)} ({g.missing_weekdays} weekdays).
              </li>
            ))}
            {trend.anomalies.map((a) => (
              <li key={a.date}>{formatDate(a.date, true)}: a single-session move of {(a.move * 100).toFixed(1)}%.</li>
            ))}
          </ul>
        </div>
      )}

      <TrendChart trend={trend} />

      <div>
        <h3 className="mb-1 text-sm font-semibold">Trend figures</h3>
        <table className="w-full text-sm">
          <tbody>
            {trend.facts.map((f) => <FactRow key={f.id} fact={f} currency={trend.currency ?? null} draft={draft} />)}
          </tbody>
        </table>
        {trend.missing.length > 0 && (
          <p className="mt-2 text-sm text-graphite">
            Not computed, not enough history: {trend.missing.map((m) => `${m.label.toLowerCase()} (${m.reason})`).join("; ")}.
          </p>
        )}
        <p className="mt-2 text-xs text-graphite">
          Rules: an uptrend needs a fitted trend above +10% a year, the price above its 50-day average and that average rising;
          a downtrend the reverse; anything else is sideways. Strength comes from how closely prices follow the fitted line.
        </p>
      </div>
    </div>
  );
}
