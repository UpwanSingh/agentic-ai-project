"use client";

import { useEffect, useId, useRef, useState } from "react";
import { api, type Listing } from "@/lib/api";

interface Props {
  value: string;
  onChange: (value: string) => void;
  selected: Listing | null;
  onSelect: (listing: Listing | null) => void;
  onResults: (results: Listing[]) => void;
  className: string;
}

/** Company or symbol search, following the ARIA combobox pattern. */
export function TickerSearch({ value, onChange, selected, onSelect, onResults, className }: Props) {
  const listId = useId();
  const [results, setResults] = useState<Listing[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [loading, setLoading] = useState(false);
  const wrapper = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const q = value.trim();
    if (q.length < 2 || selected?.symbol === value) return;
    const ctrl = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const found = await api.search(q, ctrl.signal);
        setResults(found);
        onResults(found);
        setActive(found.length ? 0 : -1);
        setOpen(true);
      } catch {
        // Aborted or offline: keep whatever the user typed.
      } finally {
        setLoading(false);
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [value, selected, onResults]);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!wrapper.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  function choose(listing: Listing) {
    onSelect(listing);
    onChange(listing.symbol);
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!open || !results.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (i + 1) % results.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i - 1 + results.length) % results.length);
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(results[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  const showList = open && value.trim().length >= 2;

  return (
    <span ref={wrapper} className="relative inline-block">
      <input
        id="ticker"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          onSelect(null);
        }}
        onFocus={() => results.length && setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder="company or symbol"
        autoComplete="off"
        spellCheck={false}
        size={Math.min(Math.max(value.length, 16), 28)}
        maxLength={40}
        className={className}
      />
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Matching listings"
          className="absolute top-full left-0 z-20 mt-2 w-[min(26rem,85vw)] overflow-hidden rounded-[10px] border border-rule bg-sheet py-1 text-base leading-normal shadow-[0_8px_24px_-12px_rgb(27_37_48/0.25)]"
        >
          {results.length === 0 && (
            <li className="px-4 py-3 text-sm text-graphite">
              {loading ? "Searching listings" : "No listed company matches. Try the full name or the NSE symbol."}
            </li>
          )}
          {results.map((r, i) => (
            <li
              key={r.symbol}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(r)}
              onMouseEnter={() => setActive(i)}
              className={`flex cursor-pointer items-baseline justify-between gap-4 px-4 py-2 ${i === active ? "bg-neel-wash" : ""}`}
            >
              <span className="min-w-0 truncate text-ink">{r.name}</span>
              <span className="shrink-0 text-sm text-graphite">
                {r.symbol}
                {r.exchange && <span className="text-graphite/80">, {r.exchange}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </span>
  );
}
