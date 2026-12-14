"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type RunDetail } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { buildEvidence, CitedText, EvidenceProvider } from "./Cite";
import { Financials, News, Risks, Sources, type ReviewDraft } from "./Findings";
import { ApprovePanel, ReviewPanel } from "./ReviewPanel";
import { RunAgain } from "./RunAgain";
import { StatusBadge } from "./StatusBadge";
import { Thesis } from "./Thesis";
import { TrendSection } from "./Trend";
import { ActivityLog, Workflow } from "./Workflow";

const POLL_MS = 1500;

const SECTIONS = [
  { id: "thesis", label: "Thesis" },
  { id: "financials", label: "Financials" },
  { id: "trend", label: "Trend" },
  { id: "risks", label: "Risks" },
  { id: "news", label: "News" },
  { id: "sources", label: "Sources" },
] as const;

const TITLE_PREFIX: Record<RunDetail["run"]["status"], string> = {
  queued: "Starting",
  running: "Researching",
  awaiting_review: "Review needed",
  completed: "Report ready",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Failed",
};

const quiet = "rounded-md border border-rule bg-sheet px-3.5 py-2 text-sm font-medium text-ink hover:border-graphite/50 disabled:opacity-60";

function Section({ id, title, aside, children }: { id: string; title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20 border-t border-rule pt-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={`${id}-title`} className="text-xl font-semibold tracking-tight">{title}</h2>
        {aside && <span className="text-sm text-graphite">{aside}</span>}
      </div>
      {children}
    </section>
  );
}

/** Outline shown where a section will appear, so the shape of the result is visible while agents work. */
function Placeholder({ id, title, waitingOn }: { id: string; title: string; waitingOn: string }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20 border-t border-rule pt-6 print:hidden">
      <h2 id={`${id}-title`} className="text-xl font-semibold tracking-tight text-graphite/70">{title}</h2>
      <p className="mt-2 text-sm text-graphite">{waitingOn}</p>
      <div aria-hidden className="mt-4 space-y-2.5">
        <div className="h-3 w-11/12 rounded-sm bg-rule-soft" />
        <div className="h-3 w-4/5 rounded-sm bg-rule-soft" />
        <div className="h-3 w-3/5 rounded-sm bg-rule-soft" />
      </div>
    </section>
  );
}

function SectionNav({ available }: { available: string }) {
  const [current, setCurrent] = useState<string>("thesis");
  useEffect(() => {
    const els = SECTIONS.map((s) => document.getElementById(s.id)).filter((e): e is HTMLElement => Boolean(e));
    const io = new IntersectionObserver(
      (entries) => {
        const top = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top) setCurrent(top.target.id);
      },
      { rootMargin: "-80px 0px -60% 0px" },
    );
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, [available]);

  return (
    <nav aria-label="Report sections" className="sticky top-0 z-10 -mx-1 border-b border-rule bg-paper/95 px-1 backdrop-blur print:hidden">
      <ul className="flex gap-1 overflow-x-auto">
        {SECTIONS.map((s) => {
          const on = current === s.id;
          const ready = available.split(",").includes(s.id);
          return (
            <li key={s.id}>
              <a
                href={`#${s.id}`}
                aria-current={on ? "location" : undefined}
                className={`relative block px-3 py-3 text-sm whitespace-nowrap ${on ? "font-semibold text-ink" : ready ? "text-graphite hover:text-ink" : "text-graphite/50"}`}
              >
                {s.label}
                {on && <span aria-hidden className="absolute inset-x-3 -bottom-px h-0.5 rounded-full bg-neel" />}
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function ReviewRecord({ reviews }: { reviews: RunDetail["reviews"] }) {
  if (!reviews.length) return null;
  const verb = { approve: "Approved", rerun: "Asked for a re-run", reject: "Rejected" };
  return (
    <section aria-labelledby="record" className="rounded-[10px] border border-rule bg-sheet px-5 py-4">
      <h3 id="record" className="text-sm font-semibold">Your review</h3>
      <ol className="mt-2 space-y-2 text-sm">
        {reviews.map((r, i) => (
          <li key={i}>
            <span className="font-medium">{verb[r.decision]}</span>
            <span className="text-graphite"> on {formatDateTime(r.at)}</span>
            {r.note && <span>: &ldquo;{r.note}&rdquo;</span>}
            {r.excluded_news?.length || r.flags?.length ? (
              <ul className="mt-1 ml-4 list-disc text-graphite marker:text-rule">
                {r.excluded_news?.length ? <li>Excluded <CitedText text={`[${r.excluded_news.join(", ")}]`} /> from the analysis</li> : null}
                {r.flags?.map((f) => (
                  <li key={f.id}>
                    Flagged <CitedText text={`[${f.id}]`} /> as unreliable{f.note ? `: ${f.note}` : ""}; points relying on it were left out
                  </li>
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}

function useReviewDraft(): ReviewDraft {
  const [flags, setFlags] = useState<Record<string, string>>({});
  const [excluded, setExcluded] = useState<string[]>([]);
  return useMemo(
    () => ({
      flags,
      excluded,
      toggleFlag: (id) =>
        setFlags((f) => {
          const next = { ...f };
          if (id in next) delete next[id];
          else next[id] = "";
          return next;
        }),
      setFlagNote: (id, note) => setFlags((f) => ({ ...f, [id]: note })),
      toggleExcluded: (id) => setExcluded((x) => (x.includes(id) ? x.filter((i) => i !== id) : [...x, id])),
    }),
    [flags, excluded],
  );
}

export function RunView() {
  const id = useSearchParams().get("id");
  // Keying by run ID resets the review draft and polling state when navigating between runs.
  return id ? <RunPage key={id} id={id} /> : <Empty message="No research run was selected." />;
}

function RunPage({ id }: { id: string }) {
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const load = useCallback(() => setRefresh((n) => n + 1), []);
  const draft = useReviewDraft();
  const started = useRef(false);

  // Fetch the run, and keep polling while agents are working.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const next = await api.getRun(id);
        if (cancelled) return;
        setDetail(next);
        setError(null);
        if (next.run.status === "queued" && !started.current) {
          // Serverless hosting: this request runs the agents, so it is not awaited here.
          started.current = true;
          api.advance(id).catch(() => {});
        }
        if (next.run.status === "running" || next.run.status === "queued") timer = setTimeout(tick, POLL_MS);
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

  const status = detail?.run.status;
  useEffect(() => {
    if (status !== "running" && status !== "queued") return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [status]);

  // The tab title tells a background tab when the run needs attention.
  const label = detail?.company?.name?.replace(/ Limited$/, "") ?? detail?.run.ticker;
  useEffect(() => {
    if (!status) return;
    document.title = `${TITLE_PREFIX[status]}: ${label} | ResearchDesk`;
    return () => {
      document.title = "ResearchDesk";
    };
  }, [status, label]);

  const evidence = useMemo(() => (detail ? buildEvidence(detail) : new Map()), [detail]);

  if (error && !detail) return <Empty message={error} />;
  if (!detail) return <main className="mx-auto max-w-[1240px] px-5 py-10 text-graphite sm:px-8">Loading research run</main>;

  const { run, company, financial, news, risk, thesis } = detail;
  const trend = detail.trend ?? null;
  const reviewing = run.status === "awaiting_review";
  const running = run.status === "running" || run.status === "queued";
  const available = [thesis && "thesis", financial && "financials", trend && "trend", risk && "risks", news && "news", financial && "sources"]
    .filter(Boolean)
    .join(",");
  const retrieved = financial?.facts[0]?.retrieved_at;
  const elapsed = running ? Math.max(0, Math.round((now - Date.parse(run.created_at)) / 1000)) : null;

  return (
    <EvidenceProvider value={evidence}>
      <main className="mx-auto max-w-[1240px] px-5 pb-24 sm:px-8">
        <div className="pt-6 print:hidden">
          <Link href="/" className="text-sm text-graphite hover:text-neel">All research</Link>
        </div>

        <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4 pt-4 pb-8">
          <div className="min-w-0">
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
              {retrieved && (
                <>
                  <dt className="text-graphite">Data as of</dt>
                  <dd className="">{formatDateTime(retrieved)}</dd>
                </>
              )}
            </dl>
          </div>
          <div className="flex flex-col items-start gap-3 sm:items-end">
            <StatusBadge status={run.status} />
            {elapsed !== null && <span className="text-sm text-graphite">Running for {elapsed} s</span>}
            <div className="flex flex-wrap gap-2 print:hidden">
              {detail.report_ready && (
                <>
                  <a href={api.reportPdfUrl(run.id)} download className={quiet}>Download PDF</a>
                  <a href={api.reportUrl(run.id)} className={quiet}>Download Markdown</a>
                </>
              )}
              {!running && run.status !== "failed" && <RunAgain run={run} className={quiet} />}
            </div>
          </div>
        </header>

        <div className="grid gap-10 lg:grid-cols-[280px_minmax(0,1fr)]">
          <aside className="order-last space-y-8 lg:sticky lg:top-6 lg:order-none lg:max-h-[calc(100dvh-3rem)] lg:self-start lg:overflow-y-auto lg:pr-2 print:hidden">
            <div>
              <h2 className="mb-3 text-sm font-semibold">Workflow</h2>
              <Workflow detail={detail} now={now} />
            </div>
            <div>
              <h2 className="mb-3 text-sm font-semibold">Activity</h2>
              <ActivityLog events={detail.events} />
            </div>
            <p className="text-xs text-graphite">Reasoning: {run.llm_mode === "rule-based" ? "built-in rules" : run.llm_mode}</p>
          </aside>

          <div className="min-w-0 space-y-10">
            <div className="space-y-4 empty:hidden print:hidden">
              {run.status === "failed" && (
                <div role="alert" className="rounded-[10px] border border-loss/30 bg-loss-wash px-5 py-4">
                  <p className="font-semibold text-loss">The run stopped before finishing.</p>
                  <p className="mt-1 text-sm">{run.error}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <RunAgain run={run} label="Try again" className="rounded-md bg-neel px-4 py-2 text-sm font-medium text-white hover:bg-[#25337f]" />
                    <Link href="/" className="text-sm font-medium text-neel hover:underline">Research a different company</Link>
                  </div>
                </div>
              )}
              {reviewing && <ReviewPanel detail={detail} draft={draft} onChange={load} />}
              {run.status === "completed" && <ApprovePanel detail={detail} onChange={load} />}
              {run.status === "approved" && (
                <p className="rounded-[10px] border border-gain/30 bg-gain-wash px-5 py-4 text-sm">
                  <span className="font-semibold text-gain">Report approved.</span> It is final and ready to share as a PDF or Markdown file.
                </p>
              )}
              {run.status === "rejected" && (
                <p className="rounded-[10px] border border-rule bg-sheet px-5 py-4 text-sm">
                  You rejected these findings, so no thesis was written. The figures below stay available for reference.
                </p>
              )}
            </div>

            <div className="space-y-10">
              {(financial || news || running) && <SectionNav available={available} />}

              {thesis ? (
                <Section id="thesis" title="Investment thesis" aside={detail.reviews.length ? "Written after your review" : undefined}>
                  <div className="space-y-8">
                    <Thesis thesis={thesis} />
                    <ReviewRecord reviews={detail.reviews} />
                  </div>
                </Section>
              ) : (
                (running || reviewing) && (
                  <Placeholder
                    id="thesis"
                    title="Investment thesis"
                    waitingOn={reviewing ? "Written after you review the findings below." : "Written after the agents finish and you review their findings."}
                  />
                )
              )}
              {financial ? (
                <Section id="financials" title="Financials" aside={financial.years.length ? `${financial.years.length} annual reports` : undefined}>
                  <Financials financial={financial} draft={reviewing ? draft : undefined} />
                </Section>
              ) : (
                running && <Placeholder id="financials" title="Financials" waitingOn="The financial analyst is reading statements and prices." />
              )}
              {trend ? (
                <Section id="trend" title="Price trend, six months" aside={trend.window ? `${trend.window.sessions} daily closes` : undefined}>
                  <TrendSection trend={trend} draft={reviewing ? draft : undefined} />
                </Section>
              ) : (
                running && <Placeholder id="trend" title="Price trend, six months" waitingOn="The technical-trend agent is reading six months of daily closes." />
              )}
              {risk ? (
                <Section id="risks" title="Risks" aside={`${risk.items.length} flagged`}>
                  <Risks risk={risk} />
                </Section>
              ) : (
                running && <Placeholder id="risks" title="Risks" waitingOn="The risk reviewer starts once the financial, news and trend agents are done." />
              )}
              {news ? (
                <Section id="news" title="News and sentiment" aside={`${news.items.length} stories considered`}>
                  <News news={news} draft={reviewing ? draft : undefined} />
                </Section>
              ) : (
                running && <Placeholder id="news" title="News and sentiment" waitingOn="The news agent is collecting recent coverage." />
              )}
              {financial && (
                <Section id="sources" title="Sources">
                  <Sources detail={detail} />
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
        </div>
      </main>
    </EvidenceProvider>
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
