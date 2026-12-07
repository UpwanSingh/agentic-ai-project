"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Composer } from "@/components/Composer";
import { StatusBadge } from "@/components/StatusBadge";
import { api, type RunRow } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

export default function Home() {
  const [runs, setRuns] = useState<RunRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [llm, setLlm] = useState<string | null>(null);

  useEffect(() => {
    api.listRuns().then(setRuns).catch((e) => setError(e.message));
    api.health().then((h) => setLlm(h.llm)).catch(() => {});
  }, []);

  return (
    <main className="mx-auto max-w-[1240px] px-5 pb-24 sm:px-8">
      <section className="pt-16 pb-14 sm:pt-24">
        <Composer />
        <p className="mt-10 max-w-[62ch] text-sm text-graphite">
          A financial analyst and a news analyst work in parallel, a risk reviewer challenges what they find, and you
          approve the findings before the thesis is written. Every figure links back to its source.
          {llm && (
            <>
              {" "}Reasoning runs on <span className="text-ink">{llm === "rule-based" ? "built-in rules (no model key set)" : llm}</span>.
            </>
          )}
        </p>
      </section>

      <section aria-labelledby="recent" className="border-t border-rule pt-8">
        <h2 id="recent" className="text-lg font-semibold">Recent research</h2>

        {error && <p className="mt-4 text-sm text-loss">Could not load past runs: {error}</p>}
        {runs && runs.length === 0 && (
          <p className="mt-4 text-graphite">Nothing here yet. Your research runs will be listed once you start one.</p>
        )}
        {runs && runs.length > 0 && (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="text-graphite">
                <tr className="border-b border-rule">
                  <th className="py-2.5 pr-4 font-medium">Company</th>
                  <th className="py-2.5 pr-4 font-medium">Objective</th>
                  <th className="py-2.5 pr-4 font-medium">Status</th>
                  <th className="py-2.5 font-medium">Started</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id} className="group border-b border-rule-soft last:border-0">
                    <td className="py-3 pr-4">
                      <Link href={`/run/?id=${r.id}`} className="font-medium text-ink group-hover:text-neel">
                        {r.company ?? r.ticker}
                      </Link>
                      <div className="text-graphite">{r.ticker}</div>
                    </td>
                    <td className="max-w-[38ch] py-3 pr-4 text-graphite">
                      <span className="line-clamp-2">{r.objective}</span>
                    </td>
                    <td className="py-3 pr-4">
                      <StatusBadge status={r.status} />
                    </td>
                    <td className="py-3 whitespace-nowrap text-graphite">{formatDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </main>
  );
}
