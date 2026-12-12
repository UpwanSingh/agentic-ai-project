"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, type RunRow } from "@/lib/api";

/** Starts a fresh run with the same symbol, objective and news window. */
export function RunAgain({ run, label = "Run again", className }: { run: RunRow; label?: string; className: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.createRun({ ticker: run.ticker, objective: run.objective, timeframe: run.timeframe });
      router.push(`/run/?id=${id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start a new run.");
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" onClick={start} disabled={busy} className={className}>
        {busy ? "Starting" : label}
      </button>
      {error && <span role="alert" className="text-sm text-loss">{error}</span>}
    </>
  );
}
