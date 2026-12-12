"use client";

import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { api, type Listing, type Timeframe } from "@/lib/api";
import { TickerSearch } from "./TickerSearch";

const TIMEFRAMES: Timeframe[] = ["1 month", "3 months", "6 months", "1 year"];
const EXAMPLES: Listing[] = [
  { symbol: "RELIANCE.NS", name: "Reliance Industries Limited", exchange: "NSE", sector: "Energy" },
  { symbol: "TCS.NS", name: "Tata Consultancy Services Limited", exchange: "NSE", sector: "Technology" },
  { symbol: "HDFCBANK.NS", name: "HDFC Bank Limited", exchange: "NSE", sector: "Financial Services" },
  { symbol: "ITC.NS", name: "ITC Limited", exchange: "NSE", sector: "Consumer Defensive" },
];
const DEFAULT_OBJECTIVE = "understand its financial health and the main debates around it";

const field =
  "border-b-2 border-rule bg-transparent px-1 font-semibold text-ink outline-none transition-colors placeholder:font-normal placeholder:text-graphite/60 hover:border-graphite/50 focus:border-neel focus-visible:outline-none";

export function Composer() {
  const router = useRouter();
  const [ticker, setTicker] = useState("");
  const [selected, setSelected] = useState<Listing | null>(null);
  const [results, setResults] = useState<Listing[]>([]);
  const [objective, setObjective] = useState(DEFAULT_OBJECTIVE);
  const [timeframe, setTimeframe] = useState<Timeframe>("3 months");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onResults = useCallback((r: Listing[]) => setResults(r), []);

  // A typed company name resolves to the best match, so runs never start on a guessed symbol.
  const looksLikeSymbol = /^[A-Z0-9&^-]+(\.[A-Z]{1,3})?$/.test(ticker.trim());
  const resolved = selected ?? (!looksLikeSymbol ? results[0] ?? null : null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ticker.trim()) {
      setError("Enter a company name or symbol to research, for example Reliance or TCS.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.createRun({ ticker: resolved?.symbol ?? ticker, objective, timeframe });
      router.push(`/run/?id=${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the research run.");
      setBusy(false);
    }
  }

  function pick(l: Listing) {
    setSelected(l);
    setTicker(l.symbol);
  }

  return (
    <form onSubmit={submit} className="max-w-[920px]">
      <p className="text-xl leading-[2.6rem] text-graphite sm:text-2xl sm:leading-[3.4rem]">
        Research{" "}
        <label className="sr-only" htmlFor="ticker">Company name or symbol</label>
        <TickerSearch
          value={ticker}
          onChange={setTicker}
          selected={selected}
          onSelect={setSelected}
          onResults={onResults}
          className={field}
        />{" "}
        to{" "}
        <label className="sr-only" htmlFor="objective">Research objective</label>
        <input
          id="objective"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          maxLength={400}
          className={`${field} w-full lg:w-auto`}
          size={Math.min(Math.max(objective.length, 20), 52)}
        />{" "}
        over the last{" "}
        <label className="sr-only" htmlFor="timeframe">News timeframe</label>
        <select
          id="timeframe"
          value={timeframe}
          onChange={(e) => setTimeframe(e.target.value as Timeframe)}
          className={`${field} cursor-pointer appearance-none pr-1`}
        >
          {TIMEFRAMES.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        .
      </p>

      <p className="mt-3 min-h-6 text-sm text-graphite" aria-live="polite">
        {resolved ? (
          <>
            Will research <span className="font-medium text-ink">{resolved.name}</span>, {resolved.symbol}
            {resolved.exchange ? ` on ${resolved.exchange}` : ""}.
          </>
        ) : ticker.trim() && looksLikeSymbol ? (
          <>Bare symbols are looked up on NSE; add .BO for BSE.</>
        ) : null}
      </p>

      <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-3">
        <button
          type="submit"
          disabled={busy}
          className="rounded-md bg-neel px-5 py-2.5 font-medium text-white transition-colors hover:bg-[#25337f] disabled:cursor-progress disabled:opacity-70"
        >
          {busy ? "Starting research" : "Start research"}
        </button>
        <p className="text-sm text-graphite">
          Try{" "}
          {EXAMPLES.map((ex, i) => (
            <span key={ex.symbol}>
              <button type="button" onClick={() => pick(ex)} className="font-medium text-ink underline decoration-rule underline-offset-4 hover:decoration-neel">
                {ex.name.replace(" Limited", "")}
              </button>
              {i < EXAMPLES.length - 1 ? ", " : ""}
            </span>
          ))}
        </p>
      </div>
      {error && (
        <p role="alert" className="mt-4 text-sm font-medium text-loss">
          {error}
        </p>
      )}
    </form>
  );
}
