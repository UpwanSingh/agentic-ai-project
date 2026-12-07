"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, type RunDetail } from "@/lib/api";
import { Financials, News, Risks } from "./Findings";
import { ApprovePanel, ReviewPanel } from "./ReviewPanel";
import { StatusBadge } from "./StatusBadge";
import { Thesis } from "./Thesis";
import { ActivityLog, Workflow } from "./Workflow";

const POLL_MS = 1500;

function Section({ id, title, aside, children }: { id: string; title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="border-t border-rule pt-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={`${id}-title`} className="text-xl font-semibold tracking-tight">{title}</h2>
        {aside && <span className="text-sm text-graphite">{aside}</span>}
      </div>
      {children}
    </section>
  );
}

export function RunView() {
  const id = useSearchParams().get("id");
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [refresh, setRefresh] = useState(0);
  const load = useCallback(() => setRefresh((n) => n + 1), []);

  // Fetch the run, and keep polling while agents are working.
  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const next = await api.getRun(id);
        if (cancelled) return;
        setDetail(next);
        setError(null);
        if (next.run.status === "running") timer = setTimeout(tick, POLL_MS);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Could not load this run.");
      }
    };
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, refresh]);

  if (!id) return <Empty message="No research run was selected." />;
  if (error && !detail) return <Empty message={error} />;
  if (!detail) return <main className="mx-auto max-w-[1240px] px-5 py-10 text-graphite sm:px-8">Loading research run</main>;

  const { run, company, financial, news, risk, thesis } = detail;
  const reviewed = detail.reviews.length > 0;

  return (
    <main className="mx-auto max-w-[1240px] px-5 pb-24 sm:px-8">
      <div className="pt-6">
        <Link href="/" className="text-sm text-graphite hover:text-neel">All research</Link>
      </div>

      <header className="flex flex-wrap items-end justify-between gap-4 pt-4 pb-8">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{company?.name ?? run.ticker}</h1>
          <p className="mt-1 text-graphite">
            {run.ticker}
            {company?.sector && <>, {company.sector}</>}
            {company?.industry && <>, {company.industry}</>}
          </p>
          <dl className="mt-3 grid max-w-[70ch] grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-sm">
            <dt className="text-graphite">Objective</dt>
            <dd>{run.objective}</dd>
            <dt className="text-graphite">News window</dt>
            <dd>Last {run.timeframe}</dd>
          </dl>
        </div>
        <StatusBadge status={run.status} />
      </header>

      <div className="grid gap-10 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="order-last space-y-8 lg:order-none lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)] lg:self-start lg:overflow-y-auto lg:pr-2">
          <div>
            <h2 className="mb-3 text-sm font-semibold">Workflow</h2>
            <Workflow detail={detail} />
          </div>
          <div>
            <h2 className="mb-3 text-sm font-semibold">Activity</h2>
            <ActivityLog events={detail.events} />
          </div>
          <p className="text-xs text-graphite">Reasoning: {run.llm_mode === "rule-based" ? "built-in rules" : run.llm_mode}</p>
        </aside>

        <div className="min-w-0 space-y-10">
          {run.status === "failed" && (
            <div role="alert" className="rounded-[10px] border border-loss/30 bg-loss-wash px-5 py-4">
              <p className="font-semibold text-loss">The run stopped before finishing.</p>
              <p className="mt-1 text-sm">{run.error}</p>
              <Link href="/" className="mt-2 inline-block text-sm font-medium text-neel hover:underline">Start a new run</Link>
            </div>
          )}
          {run.status === "awaiting_review" && <ReviewPanel detail={detail} onChange={load} />}
          {run.status === "completed" && <ApprovePanel detail={detail} onChange={load} />}
          {run.status === "approved" && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-gain/30 bg-gain-wash px-5 py-4">
              <p className="text-sm"><span className="font-semibold text-gain">Report approved.</span> It is final and ready to share.</p>
              <a href={api.reportUrl(run.id)} className="rounded-md border border-rule bg-sheet px-4 py-2 text-sm font-medium hover:border-graphite/50">
                Download report
              </a>
            </div>
          )}
          {run.status === "rejected" && (
            <p className="rounded-[10px] border border-rule bg-sheet px-5 py-4 text-sm">
              You rejected these findings, so no thesis was written. The figures below stay available for reference.
            </p>
          )}
          {run.status === "running" && !financial && !news && (
            <p className="text-graphite">The agents are gathering statements, prices and news. This usually takes under a minute.</p>
          )}

          {thesis && (
            <Section id="thesis" title="Investment thesis" aside={reviewed ? "Written after your review" : undefined}>
              <Thesis thesis={thesis} />
            </Section>
          )}
          {financial && (
            <Section id="financials" title="Financials" aside={financial.years.length ? `${financial.years.length} annual reports` : undefined}>
              <Financials financial={financial} />
            </Section>
          )}
          {risk && (
            <Section id="risks" title="Risks" aside={`${risk.items.length} flagged`}>
              <Risks risk={risk} />
            </Section>
          )}
          {news && (
            <Section id="news" title="News and sentiment" aside={`${news.tone.total} stories`}>
              <News news={news} />
            </Section>
          )}
          {(thesis || financial) && (
            <p className="max-w-[70ch] border-t border-rule pt-6 text-xs text-graphite">
              Produced by an automated research tool for decision support. It is not investment advice and does not recommend
              buying, selling or holding any security. Figures come from Yahoo Finance and news from Google News and Yahoo
              Finance; verify them against company filings before relying on them.
            </p>
          )}
        </div>
      </div>
    </main>
  );
}

function Empty({ message }: { message: string }) {
  return (
    <main className="mx-auto max-w-[1240px] px-5 py-16 sm:px-8">
      <p className="text-lg">{message}</p>
      <Link href="/" className="mt-3 inline-block font-medium text-neel hover:underline">Go to all research</Link>
    </main>
  );
}
