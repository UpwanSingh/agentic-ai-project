"use client";

import { createContext, Fragment, useContext, useEffect, useRef, useState } from "react";
import type { RunDetail } from "@/lib/api";
import { formatDate, formatDateTime, formatValue } from "@/lib/format";

const TARGET: Record<string, string> = { F: "fact", N: "news", R: "risk", T: "fact" };

export interface Evidence {
  kind: "Figure" | "Trend figure" | "Headline" | "Risk";
  title: string;
  value?: string;
  lines: string[];
  url?: string;
  note?: string;
}

const EvidenceContext = createContext<Map<string, Evidence>>(new Map());

/** Builds a lookup of every citable item in a run, used by citation previews. */
export function buildEvidence(detail: RunDetail): Map<string, Evidence> {
  const map = new Map<string, Evidence>();
  const flags = new Map(detail.reviews.flatMap((r) => r.flags ?? []).map((f) => [f.id, f.note]));
  const cur = detail.financial?.currency;
  const trendFacts = (detail.trend?.facts ?? []).map((f) => ({ f, kind: "Trend figure" as const, cur: detail.trend?.currency ?? cur }));
  for (const { f, kind, cur: c } of [...(detail.financial?.facts ?? []).map((f) => ({ f, kind: "Figure" as const, cur })), ...trendFacts]) {
    map.set(f.id, {
      kind,
      title: f.label,
      value: formatValue(f.value, f.unit, c),
      lines: [
        [f.period, f.basis === "reported" ? "as reported" : "computed by ResearchDesk"].filter(Boolean).join(", "),
        ...(f.formula ? [`Formula: ${f.formula}`] : []),
        `${f.source}, retrieved ${formatDateTime(f.retrieved_at)}`,
      ],
      url: f.url,
      note: flags.has(f.id) ? `You flagged this as unreliable${flags.get(f.id) ? `: ${flags.get(f.id)}` : ""}` : undefined,
    });
  }
  for (const n of detail.news?.items ?? []) {
    map.set(n.id, {
      kind: "Headline",
      title: n.title,
      lines: [[n.publisher, formatDate(n.published)].filter(Boolean).join(", "), `Tone: ${n.sentiment}`],
      url: n.url,
      note: n.excluded ? "You excluded this headline from the analysis" : undefined,
    });
  }
  for (const r of detail.risk?.items ?? []) {
    map.set(r.id, { kind: "Risk", title: r.title, value: `${r.severity} severity`, lines: [r.detail] });
  }
  return map;
}

export function EvidenceProvider({ value, children }: { value: Map<string, Evidence>; children: React.ReactNode }) {
  return <EvidenceContext.Provider value={value}>{children}</EvidenceContext.Provider>;
}

export function jumpTo(id: string) {
  const el = document.getElementById(`${TARGET[id[0]] ?? "fact"}-${id}`);
  if (!el) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
  el.classList.remove("cited");
  void el.offsetWidth; // restart the highlight if the same figure is cited twice
  el.classList.add("cited");
}

export function Cite({ id }: { id: string }) {
  const evidence = useContext(EvidenceContext).get(id);
  const [open, setOpen] = useState(false);
  const [alignRight, setAlignRight] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const popId = `cite-${id}`;

  const show = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const rect = anchor.current?.getBoundingClientRect();
      setAlignRight(Boolean(rect && rect.left + 300 > window.innerWidth - 16));
      setOpen(true);
    }, 120);
  };
  const hide = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setOpen(false), 150);
  };
  useEffect(() => () => clearTimeout(timer.current), []);

  return (
    <span ref={anchor} className="relative inline-block" onMouseEnter={show} onMouseLeave={hide}>
      <button
        type="button"
        onClick={() => jumpTo(id)}
        onFocus={show}
        onBlur={hide}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        aria-describedby={open ? popId : undefined}
        className={`mx-0.5 inline-flex translate-y-[-1px] items-center rounded-[4px] px-1.5 font-sans text-xs leading-5 font-medium hover:bg-neel hover:text-white ${
          evidence?.note ? "bg-caution-wash text-caution" : "bg-neel-wash text-neel"
        }`}
        aria-label={`${id}${evidence ? `: ${evidence.title}` : ""}. Show in context`}
      >
        {id}
      </button>
      {open && evidence && (
        <span
          id={popId}
          role="tooltip"
          className={`absolute top-full z-30 mt-1.5 block w-[18.5rem] rounded-[10px] whitespace-normal break-words border border-rule bg-sheet p-3.5 text-left font-sans text-sm leading-snug font-normal text-ink shadow-[0_10px_30px_-14px_rgb(27_37_48/0.35)] ${
            alignRight ? "right-0" : "left-0"
          }`}
        >
          <span className="block text-xs text-graphite">{evidence.kind} {id}</span>
          <span className="mt-0.5 block font-medium">{evidence.title}</span>
          {evidence.value && <span className="mt-1 block text-lg font-semibold">{evidence.value}</span>}
          {evidence.lines.map((l) => (
            <span key={l} className="mt-1 block text-xs text-graphite">{l}</span>
          ))}
          {evidence.note && <span className="mt-2 block rounded bg-caution-wash px-2 py-1 text-xs text-caution">{evidence.note}</span>}
          <span className="mt-2.5 flex gap-4 text-xs font-medium">
            <button type="button" className="text-neel hover:underline" onClick={() => jumpTo(id)}>Show in context</button>
            {evidence.url && (
              <a href={evidence.url} target="_blank" rel="noreferrer" className="text-neel hover:underline">Open source</a>
            )}
          </span>
        </span>
      )}
    </span>
  );
}

export function Cites({ ids }: { ids: string[] }) {
  if (!ids.length) return null;
  return (
    <span className="whitespace-nowrap">
      {ids.map((id) => (
        <Cite key={id} id={id} />
      ))}
    </span>
  );
}

const CITATION = /[[(]((?:[FNRT]\d+(?:,\s*)?)+)[\])]/g;

/** IDs already cited inline in text, so evidence lists can skip them. */
export function citedIn(text: string): Set<string> {
  return new Set([...text.matchAll(CITATION)].flatMap((m) => m[1].split(/,\s*/)));
}

/** Text with its inline citations, followed by any evidence IDs the text does not already cite. */
export function CitedTextWithEvidence({ text, evidence }: { text: string; evidence: string[] }) {
  const cited = citedIn(text);
  const rest = evidence.filter((id, i) => !cited.has(id) && evidence.indexOf(id) === i);
  return (
    <>
      <CitedText text={text} />
      {rest.length > 0 && <> <Cites ids={rest} /></>}
    </>
  );
}

/** Renders model or rule text, turning [F3], [F3, N2] or (F3) references into citation buttons. */
export function CitedText({ text }: { text: string }) {
  const parts = text.split(/([[(](?:[FNRT]\d+(?:,\s*)?)+[\])])/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = part.match(/^[[(]((?:[FNRT]\d+(?:,\s*)?)+)[\])]$/);
        if (!match) return <Fragment key={i}>{part}</Fragment>;
        return <Cites key={i} ids={match[1].split(/,\s*/)} />;
      })}
    </>
  );
}
