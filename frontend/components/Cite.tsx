"use client";

import { Fragment } from "react";

const TARGET: Record<string, string> = { F: "fact", N: "news", R: "risk" };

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
  return (
    <button
      type="button"
      onClick={() => jumpTo(id)}
      className="mx-0.5 inline-flex translate-y-[-1px] items-center rounded-[4px] bg-neel-wash px-1.5 font-sans text-xs leading-5 font-medium text-neel hover:bg-neel hover:text-white"
      aria-label={`Show source ${id}`}
    >
      {id}
    </button>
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

/** Renders model or rule text, turning [F3] or [F3, N2] references into citation buttons. */
export function CitedText({ text }: { text: string }) {
  const parts = text.split(/(\[(?:[FNR]\d+(?:,\s*)?)+\])/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = part.match(/^\[((?:[FNR]\d+(?:,\s*)?)+)\]$/);
        if (!match) return <Fragment key={i}>{part}</Fragment>;
        return <Cites key={i} ids={match[1].split(/,\s*/)} />;
      })}
    </>
  );
}
