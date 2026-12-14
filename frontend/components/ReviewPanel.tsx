"use client";

import { useState } from "react";
import { api, type RunDetail } from "@/lib/api";
import type { ReviewDraft } from "./Findings";

const primary = "rounded-md bg-neel px-4 py-2 text-sm font-medium text-white hover:bg-[#25337f] disabled:opacity-60";
const secondary = "rounded-md border border-rule bg-sheet px-4 py-2 text-sm font-medium text-ink hover:border-graphite/50 disabled:opacity-60";

export function ReviewPanel({ detail, draft, onChange }: { detail: RunDetail; draft: ReviewDraft; onChange: () => void }) {
  const [note, setNote] = useState("");
  const [rerunOpen, setRerunOpen] = useState(false);
  const [agents, setAgents] = useState<string[]>(["news"]);
  const [query, setQuery] = useState(detail.news?.query ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const highRisks = detail.risk?.items.filter((r) => r.severity === "high").length ?? 0;
  const nFlags = Object.keys(draft.flags).length;
  const nExcluded = draft.excluded.length;

  function send(decision: "approve" | "rerun" | "reject") {
    setBusy(true);
    setError(null);
    const sent = api.review(detail.run.id, {
      decision,
      note,
      agents: decision === "rerun" ? agents : [],
      news_query: decision === "rerun" && agents.includes("news") && query.trim() ? query : undefined,
      excluded_news: decision === "approve" ? draft.excluded : [],
      flags: decision === "approve" ? Object.entries(draft.flags).map(([id, note]) => ({ id, note })) : [],
    });
    // On serverless hosting the request stays open while the agents work, so start
    // following progress as soon as the run has been picked up rather than when it ends.
    const follow = setTimeout(onChange, 600);
    sent.then(onChange).catch((e) => {
      clearTimeout(follow);
      setError(e instanceof Error ? e.message : "Could not send your decision.");
      setBusy(false);
    });
  }

  return (
    <section aria-labelledby="review-title" className="rounded-[10px] border border-caution/40 bg-caution-wash/60 p-5 sm:p-6">
      <h2 id="review-title" className="text-lg font-semibold">Review the findings before the thesis is written</h2>
      <p className="mt-1 max-w-[70ch] text-sm text-graphite">
        Check the figures, risks and coverage below.
        {highRisks > 0 && ` The risk reviewer flagged ${highRisks} high-severity ${highRisks === 1 ? "issue" : "issues"}.`} Your
        note is kept in the audit trail and passed to the thesis writer.
      </p>
      <p className="mt-3 text-sm">
        {nFlags + nExcluded === 0 ? (
          <span className="text-graphite">
            Nothing marked yet. Use <span className="font-medium text-ink">Flag</span> on a figure or{" "}
            <span className="font-medium text-ink">Exclude</span> on a headline below to correct the evidence before approving.
          </span>
        ) : (
          <span className="font-medium">
            {[
              nExcluded && `${nExcluded} ${nExcluded === 1 ? "headline" : "headlines"} excluded`,
              nFlags && `${nFlags} ${nFlags === 1 ? "figure" : "figures"} flagged`,
            ].filter(Boolean).join(", ")}
            <span className="font-normal text-graphite">. These apply when you approve.</span>
          </span>
        )}
      </p>

      <label htmlFor="review-note" className="mt-4 block text-sm font-medium">
        Note for the record <span className="font-normal text-graphite">(optional)</span>
      </label>
      <textarea
        id="review-note"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        rows={2}
        maxLength={1000}
        placeholder="For example: margins look consistent with the annual report"
        className="mt-1.5 w-full max-w-[70ch] rounded-md border border-rule bg-sheet px-3 py-2 text-sm placeholder:text-graphite/60 focus:border-neel focus:outline-none"
      />

      {rerunOpen && (
        <fieldset className="mt-4 max-w-[70ch] rounded-md border border-rule bg-sheet p-4">
          <legend className="px-1 text-sm font-medium">Agents to run again</legend>
          <div className="flex flex-wrap gap-5">
            {[
              ["financial", "Financial analyst"],
              ["news", "News and sentiment"],
              ["trend", "Technical trend"],
            ].map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={agents.includes(value)}
                  onChange={(e) => setAgents(e.target.checked ? [...agents, value] : agents.filter((a) => a !== value))}
                  className="size-4 accent-neel"
                />
                {label}
              </label>
            ))}
          </div>
          {agents.includes("news") && (
            <div className="mt-3">
              <label htmlFor="news-query" className="block text-sm text-graphite">News search terms</label>
              <input
                id="news-query"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                maxLength={120}
                className="mt-1 w-full rounded-md border border-rule px-3 py-1.5 text-sm focus:border-neel focus:outline-none"
              />
            </div>
          )}
          <button type="button" disabled={busy || agents.length === 0} onClick={() => send("rerun")} className={`${primary} mt-4`}>
            Re-run selected agents
          </button>
        </fieldset>
      )}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy} onClick={() => send("approve")} className={primary}>
          {nFlags + nExcluded ? "Approve with corrections" : "Approve findings"}
        </button>
        <button type="button" disabled={busy} onClick={() => setRerunOpen(!rerunOpen)} className={secondary} aria-expanded={rerunOpen}>
          {rerunOpen ? "Cancel re-run" : "Re-run agents"}
        </button>
        <button type="button" disabled={busy} onClick={() => send("reject")} className="px-2 py-2 text-sm font-medium text-loss hover:underline">
          Reject findings
        </button>
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-loss">{error}</p>}
    </section>
  );
}

export function ApprovePanel({ detail, onChange }: { detail: RunDetail; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function approve() {
    setBusy(true);
    try {
      await api.approve(detail.run.id);
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not approve the report.");
      setBusy(false);
    }
  }

  return (
    <section className="flex flex-wrap items-center justify-between gap-4 rounded-[10px] border border-neel/25 bg-neel-wash/70 px-5 py-4">
      <p className="text-sm">
        <span className="font-semibold">The report is ready.</span>{" "}
        <span className="text-graphite">Read it through, then approve it to mark it final.</span>
      </p>
      <div className="flex gap-3">
        <a href={api.reportPdfUrl(detail.run.id)} download className={secondary}>Download PDF</a>
        <button type="button" onClick={approve} disabled={busy} className={primary}>Approve report</button>
      </div>
      {error && <p role="alert" className="w-full text-sm font-medium text-loss">{error}</p>}
    </section>
  );
}
