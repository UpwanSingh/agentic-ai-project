"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Composer } from "@/components/Composer";
import { Outcome } from "@/components/Outcome";
import { RunAgain } from "@/components/RunAgain";
import { StatusBadge } from "@/components/StatusBadge";
import { api, type RunRow, type RunStatus } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

const FILTERS: { label: string; match: (s: RunStatus) => boolean }[] = [
  { label: "All", match: () => true },
  { label: "Needs you", match: (s) => s === "awaiting_review" || s === "completed" },
  { label: "In progress", match: (s) => s === "running" || s === "queued" },
  { label: "Approved", match: (s) => s === "approved" },
  { label: "Stopped", match: (s) => s === "rejected" || s === "failed" },
];

export default function Home() {
  const [runs, setRuns] = useState<RunRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [llm, setLlm] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState(0);

  useEffect(() => {
    api.listRuns().then(setRuns).catch((e) => setError(e.message));
    api.health().then((h) => setLlm(h.llm)).catch(() => {});
  }, []);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (runs ?? []).filter(
      (r) =>
        FILTERS[filter].match(r.status) &&
        (!q || [r.company, r.ticker, r.objective].some((v) => v?.toLowerCase().includes(q))),
    );
  }, [runs, query, filter]);

  const counts = useMemo(() => FILTERS.map((f) => (runs ?? []).filter((r) => f.match(r.status)).length), [runs]);

  return (
    <main className="mx-auto max-w-[1240px] px-5 pb-24 sm:px-8">
      <section className="pt-16 pb-14 sm:pt-24">
        <Composer />
        <p className="mt-10 max-w-[62ch] text-sm text-graphite">
          A financial analyst, a news analyst and a technical-trend analyst work in parallel, a risk reviewer
          challenges what they find, and you check the evidence before the thesis is written. Every figure links back
          to its source.
          {llm && (
            <>
              {" "}Reasoning runs on <span className="text-ink">{llm === "rule-based" ? "built-in rules" : llm}</span>.
            </>
          )}
        </p>
      </section>

      <section aria-labelledby="recent" className="border-t border-rule pt-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 id="recent" className="text-lg font-semibold">Research runs</h2>
          {runs && runs.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <div role="radiogroup" aria-label="Filter by status" className="flex rounded-md border border-rule bg-sheet p-0.5 text-sm">
                {FILTERS.map((f, i) => (
                  <button
                    key={f.label}
                    role="radio"
                    aria-checked={filter === i}
                    onClick={() => setFilter(i)}
                    className={`rounded-[5px] px-2.5 py-1 ${filter === i ? "bg-ink text-white" : "text-graphite hover:text-ink"}`}
                  >
                    {f.label}
                    <span className={`ml-1.5 ${filter === i ? "text-white/70" : "text-graphite/70"}`}>{counts[i]}</span>
                  </button>
                ))}
              </div>
              <label className="sr-only" htmlFor="run-search">Search runs</label>
              <input
                id="run-search"
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search company or objective"
                className="w-60 rounded-md border border-rule bg-sheet px-3 py-1.5 text-sm placeholder:text-graphite/60 focus:border-neel focus:outline-none"
              />
            </div>
          )}
        </div>

        {error && <p className="mt-4 text-sm text-loss">Could not load past runs: {error}</p>}
        {runs && runs.length === 0 && (
          <p className="mt-4 text-graphite">Nothing here yet. Your research runs will be listed once you start one.</p>
        )}
        {runs && runs.length > 0 && visible.length === 0 && (
          <p className="mt-6 text-graphite">
            No runs match.{" "}
            <button className="font-medium text-neel hover:underline" onClick={() => { setQuery(""); setFilter(0); }}>
              Clear search and filter
            </button>
          </p>
        )}
        {visible.length > 0 && (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="text-graphite">
                <tr className="border-b border-rule">
                  <th className="py-2.5 pr-4 font-medium">Company</th>
                  <th className="py-2.5 pr-4 font-medium">Objective</th>
                  <th className="py-2.5 pr-4 font-medium">Status</th>
                  <th className="py-2.5 pr-4 font-medium">Outcome</th>
                  <th className="py-2.5 pr-4 font-medium">Started</th>
                  <th className="py-2.5 font-medium"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr key={r.id} className="group border-b border-rule-soft last:border-0">
                    <td className="py-3 pr-4">
                      <Link href={`/run/?id=${r.id}`} className="font-medium text-ink group-hover:text-neel">
                        {r.company ?? r.ticker}
                      </Link>
                      <div className="text-graphite">{r.ticker}</div>
                    </td>
                    <td className="max-w-[32ch] py-3 pr-4 text-graphite">
                      <span className="line-clamp-2">{r.objective}</span>
                    </td>
                    <td className="py-3 pr-4"><StatusBadge status={r.status} /></td>
                    <td className="py-3 pr-4"><Outcome run={r} /></td>
                    <td className="py-3 pr-4 whitespace-nowrap text-graphite">{formatDateTime(r.created_at)}</td>
                    <td className="py-3 text-right">
                      <RunAgain run={r} className="text-sm whitespace-nowrap text-graphite hover:text-neel hover:underline disabled:opacity-60" />
                    </td>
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
