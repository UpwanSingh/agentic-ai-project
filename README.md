# ResearchDesk AI

Specialised agents research a listed company, a human approves the findings, and the system writes a
source-backed report with bull and bear cases. Research support only: it never gives investment advice
or places trades.

This is Phase 0 of the [project proposal](#roadmap): one company per run, four agents, one review checkpoint,
and a report you can export.

## How a run works

```
plan ──┬── financial analyst ──┐
       └── news and sentiment ─┴── risk reviewer ── your review ──┬── approve ── thesis and report
                                                                  ├── re-run ── (financial and/or news again)
                                                                  └── reject ── stop
```

- **Orchestrator** (LangGraph) plans the run, runs independent agents in parallel, pauses for review and resumes.
- **Financial analyst** reads four years of statements and prices and computes 25 ratios and multiples in Python.
- **News and sentiment** pulls recent coverage, drops market round-ups and off-topic stories, and scores tone.
- **Risk reviewer** applies stated thresholds (leverage, liquidity, cash flow, valuation, volatility, sentiment)
  and challenges the optimistic reading.
- **Thesis and report** builds bull, bear and mixed points from the evidence and lists where agents disagree
  instead of averaging them away.

Every figure has an ID (`F3`, `N2`, `R1`), a source URL, a period and a retrieval time. The language model only
writes summaries and questions; it never computes numbers. External text is passed to it as untrusted data.
Every agent step and human decision goes into an audit log shown in the UI.

## Free services used

| Need | Service | Key needed |
|---|---|---|
| Statements, prices, company profile | Yahoo Finance via `yfinance` | No |
| News | Google News RSS and Yahoo Finance news | No |
| Language model | Groq free tier (any OpenAI-compatible endpoint works) | Free key, optional |
| Hosting | Render free web service | Free account |

Without `LLM_API_KEY` the app still runs end to end: summaries and headline tone come from built-in rules.

## Run locally

Requirements: Python 3.12, Node 20+, pnpm.

```bash
# backend
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # optional: add your Groq key
set -a; source .env; set +a
.venv/bin/uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
pnpm install
pnpm dev               # http://localhost:3000, talks to the API on :8000
```

Tests: `cd backend && .venv/bin/python -m pytest`.

Or run the production image: `docker build -t researchdesk . && docker run -p 8000:8000 -e LLM_API_KEY=... researchdesk`,
then open http://localhost:8000.

## Deploy free on Render

1. Sign in at [render.com](https://render.com) with GitHub and allow access to this repository.
2. New, then Blueprint, pick this repository. Render reads `render.yaml`.
3. Paste your Groq key into `LLM_API_KEY` (or leave it empty) and deploy.

The free plan sleeps after 15 minutes without traffic, so the first request after that takes about a minute.
Its disk is not persistent: past runs are lost on each redeploy or restart. Move to a free Postgres
(Neon or Supabase) in Phase 1 to keep them.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/runs` | Start a run: `{ticker, objective, timeframe}` |
| `GET` | `/api/runs` | List runs |
| `GET` | `/api/runs/{id}` | Run status, findings, thesis and activity log |
| `POST` | `/api/runs/{id}/review` | `{decision: approve, rerun or reject, note, agents, news_query}` |
| `POST` | `/api/runs/{id}/approve` | Approve the final report |
| `GET` | `/api/runs/{id}/report.md` | Download the report as Markdown |

## Known limits

- `yfinance` is an unofficial Yahoo client. It can be rate-limited, especially from shared cloud IPs; responses are
  cached for six hours to reduce calls. Banks and insurers report different line items, so some ratios show as
  not reported.
- Google News RSS is meant for personal, non-commercial use. That is fine for a student prototype; switch to a
  licensed news API before any commercial use.
- Headline tone is a rough signal, not a reading of the articles.

## Roadmap

Phase 1 adds Postgres and a fuller dashboard, Phase 2 the Market and Valuation agents, then fuller
human-in-the-loop controls, PDF export, a vector store of past research, and hardening.
