const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

export type RunStatus = "queued" | "running" | "awaiting_review" | "completed" | "approved" | "rejected" | "failed";
export type Timeframe = "1 month" | "3 months" | "6 months" | "1 year";
export type AgentName = "orchestrator" | "financial" | "news" | "trend" | "risk" | "human" | "thesis";

export interface RunRow {
  id: string;
  ticker: string;
  company: string | null;
  objective: string;
  timeframe: Timeframe;
  status: RunStatus;
  llm_mode: string;
  error: string | null;
  created_at: string;
  updated_at: string;
  bull: number | null;
  bear: number | null;
  conflicts: number | null;
}

export interface Listing {
  symbol: string;
  name: string;
  exchange: string | null;
  sector: string | null;
}

export interface ActivityEvent {
  seq: number;
  at: string;
  agent: AgentName;
  kind: "started" | "done" | "alert" | "review" | "decision" | "error";
  message: string;
}

export interface Fact {
  id: string;
  key: string;
  label: string;
  value: number;
  unit: "currency" | "pct" | "x" | "price" | "number";
  period: string | null;
  basis: "reported" | "computed";
  formula: string | null;
  source: string;
  url: string;
  retrieved_at: string;
}

export interface NewsItem {
  id: string;
  title: string;
  summary: string;
  url: string;
  publisher: string;
  published: string | null;
  via: string;
  sentiment: "positive" | "negative" | "neutral";
  scored_by: "model" | "lexicon";
  excluded?: boolean;
}

export interface RiskItem {
  id: string;
  category: string;
  severity: "high" | "medium" | "low";
  title: string;
  detail: string;
  evidence: string[];
}

/** Output of the technical-trend agent. Indicators it could not compute are listed in `missing`, never estimated. */
export interface Trend {
  status: "ok" | "partial" | "unavailable";
  reason: string | null;
  label: "uptrend" | "downtrend" | "sideways" | null;
  strength: "strong" | "moderate" | "weak" | null;
  window: { start: string; end: string; days: number; sessions: number; expected_sessions: number; coverage: number } | null;
  gaps: { after: string; before: string; missing_weekdays: number }[];
  rejected: Record<string, number>;
  anomalies: { date: string; move: number }[];
  missing: { key: string; label: string; reason: string }[];
  notes: string[];
  facts: Fact[];
  series: { date: string; close: number; sma_20: number | null; sma_50: number | null }[];
  summary: string;
  summary_by?: "model" | "rules";
  currency?: string | null;
}

export interface Signal {
  stance: "bull" | "bear" | "neutral";
  agent: AgentName;
  text: string;
  evidence: string[];
}

export interface Conflict {
  title: string;
  a: { agent: AgentName; claim: string; evidence: string[] };
  b: { agent: AgentName; claim: string; evidence: string[] };
}

export interface Flag {
  id: string;
  note: string;
}

export interface Review {
  decision: "approve" | "rerun" | "reject";
  note: string;
  agents: string[];
  flags?: Flag[];
  excluded_news?: string[];
  at: string;
}

export interface ReviewPayload {
  decision: Review["decision"];
  note: string;
  agents?: string[];
  news_query?: string;
  excluded_news?: string[];
  flags?: Flag[];
}

export interface RunDetail {
  run: RunRow;
  events: ActivityEvent[];
  company: { ticker: string; name: string; sector: string | null; industry: string | null; exchange: string | null } | null;
  plan: { agent: string; task: string; after: string[] }[];
  financial: {
    facts: Fact[];
    summary: string;
    currency: string | null;
    series: { date: string; close: number }[];
    years: {
      label: string;
      revenue: number | null;
      net_income: number | null;
      operating_margin: number | null;
      net_margin: number | null;
      free_cash_flow: number | null;
    }[];
    lender?: boolean;
  } | null;
  news: {
    items: NewsItem[];
    tone: { positive: number; negative: number; neutral: number; total: number; net: number };
    summary: string;
    themes: string[];
    query: string;
    days: number;
    excluded?: string[];
  } | null;
  /** Absent or null for runs made before the trend agent was added. */
  trend?: Trend | null;
  risk: { items: RiskItem[]; summary: string; challenges: { text: string; evidence: string[] }[] } | null;
  thesis: {
    signals: Signal[];
    conflicts: Conflict[];
    balance: { bull: number; bear: number; neutral: number };
    summary: string;
    questions: string[];
  } | null;
  reviews: Review[];
  report_ready: boolean;
  report_generated_at: string | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let message = `Request failed with status ${res.status}.`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join(" ");
    } catch {}
    throw new Error(message);
  }
  return res.json();
}

export const api = {
  health: () => request<{ ok: boolean; llm: string }>("/api/health"),
  listRuns: () => request<RunRow[]>("/api/runs"),
  search: (q: string, signal?: AbortSignal) => request<Listing[]>(`/api/search?q=${encodeURIComponent(q)}`, { signal }),
  getRun: (id: string) => request<RunDetail>(`/api/runs/${id}`),
  createRun: (body: { ticker: string; objective: string; timeframe: Timeframe }) =>
    request<{ id: string }>("/api/runs", { method: "POST", body: JSON.stringify(body) }),
  review: (id: string, body: ReviewPayload) =>
    request<{ ok: boolean }>(`/api/runs/${id}/review`, { method: "POST", body: JSON.stringify(body) }),
  approve: (id: string) => request<{ ok: boolean }>(`/api/runs/${id}/approve`, { method: "POST" }),
  // Serverless hosting starts queued runs from the browser; the request stays open while agents work.
  advance: (id: string) => request<{ ok: boolean }>(`/api/runs/${id}/advance`, { method: "POST" }),
  reportUrl: (id: string) => `${BASE}/api/runs/${id}/report.md`,
  reportPdfUrl: (id: string) => `${BASE}/api/runs/${id}/report.pdf`,
};
