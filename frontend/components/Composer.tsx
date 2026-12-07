"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, type Timeframe } from "@/lib/api";

const TIMEFRAMES: Timeframe[] = ["1 month", "3 months", "6 months", "1 year"];
const EXAMPLES = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC"];
const DEFAULT_OBJECTIVE = "understand its financial health and the main debates around it";

const field =
  "border-b-2 border-rule bg-transparent px-1 font-semibold text-ink outline-none transition-colors placeholder:font-normal placeholder:text-graphite/60 hover:border-graphite/50 focus:border-neel focus-visible:outline-none";

export function Composer() {
  const router = useRouter();
  const [ticker, setTicker] = useState("");
  const [objective, setObjective] = useState(DEFAULT_OBJECTIVE);
  const [timeframe, setTimeframe] = useState<Timeframe>("3 months");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ticker.trim()) {
      setError("Enter a ticker symbol to research, for example RELIANCE.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.createRun({ ticker, objective, timeframe });
      router.push(`/run/?id=${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the research run.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="max-w-[920px]" aria-describedby="composer-help">
      <p className="text-xl leading-[2.6rem] text-graphite sm:text-2xl sm:leading-[3.4rem]">
        Research{" "}
        <label className="sr-only" htmlFor="ticker">Ticker symbol</label>
        <input
          id="ticker"
          value={ticker}
          onChange={(e) => setTicker(e.target.value.toUpperCase())}
          placeholder="TICKER"
          autoComplete="off"
          spellCheck={false}
          size={Math.max(ticker.length, 7)}
          maxLength={20}
          className={`${field} uppercase`}
        />{" "}
        to{" "}
        <label className="sr-only" htmlFor="objective">Research objective</label>
        <input
          id="objective"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          maxLength={400}
          className={`${field} w-full sm:w-auto`}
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

      <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3">
        <button
          type="submit"
          disabled={busy}
          className="rounded-md bg-neel px-5 py-2.5 font-medium text-white transition-colors hover:bg-[#25337f] disabled:cursor-progress disabled:opacity-70"
        >
          {busy ? "Starting research" : "Start research"}
        </button>
        <p id="composer-help" className="text-sm text-graphite">
          Try{" "}
          {EXAMPLES.map((ex, i) => (
            <span key={ex}>
              <button type="button" onClick={() => setTicker(ex)} className="font-medium text-ink underline decoration-rule underline-offset-4 hover:decoration-neel">
                {ex}
              </button>
              {i < EXAMPLES.length - 1 ? ", " : ""}
            </span>
          ))}
          . Symbols are looked up on NSE; add .BO for BSE.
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
