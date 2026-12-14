# ResearchDesk AI

Specialised agents research a listed company, a human approves the findings, and the system writes a
source-backed report with bull and bear cases. Research support only: it never gives investment advice
or places trades.

**Live:** https://researchdesk-eight.vercel.app

This is Phase 0 of the [project proposal](#roadmap): one company per run, five agents, one review checkpoint,
and a report you can export.

## How a run works

```
plan ──┬── financial analyst ──┐
       ├── news and sentiment ─┼── risk reviewer ── your review ──┬── approve ── thesis and report
       └── technical trend ────┘                                  ├── re-run ── (any of the three analysts again)
                                                                  └── reject ── stop
```

- **Orchestrator** (LangGraph) plans the run, runs independent agents in parallel, pauses for review and resumes.
- **Financial analyst** reads four years of statements and prices and computes 25 ratios and multiples in Python.
- **News and sentiment** pulls recent coverage, drops market round-ups and off-topic stories, and scores tone.
- **Technical trend** reads six months of daily closes and computes moving averages, RSI, a fitted trend and
  drawdown, then labels the trend by stated rules. Gaps and malformed prices are reported, never filled in.
  See [docs/technical-trend-agent.md](docs/technical-trend-agent.md).
- **Risk reviewer** applies stated thresholds (leverage, liquidity, cash flow, valuation, volatility, sentiment)
  and challenges the optimistic reading.
- **Thesis and report** builds bull, bear and mixed points from the evidence and lists where agents disagree
  instead of averaging them away.

Every figure has an ID (`F3`, `N2`, `R1`, `T2`), a source URL, a period and a retrieval time. The language model only
writes summaries and questions; it never computes numbers. External text is passed to it as untrusted data.
Every agent step and human decision goes into an audit log shown in the UI.

The group project report, updated for the technical-trend agent, is in
[docs/report/ResearchDesk-AI-Project-Report.pdf](docs/report/ResearchDesk-AI-Project-Report.pdf)
(editable copy: [.docx](docs/report/ResearchDesk-AI-Project-Report.docx)).

## Free services used

| Need | Service | Key needed |
|---|---|---|
| Statements, prices, company profile | Yahoo Finance via `yfinance` | No |
| News | Google News RSS and Yahoo Finance news | No |
| Language model | Gemini free tier (`gemini-3.5-flash`, `gemini-flash-lite-latest`) on the live site; Pollinations' keyless tier if no key is set | Free Gemini key |
| Hosting | Vercel Hobby (dashboard and API) | Free account |
| Database | Neon Postgres free plan, through the Vercel Marketplace | No (provisioned by Vercel) |

With `LLM_API_KEY` set, every agent uses the model: the main model writes the financial, risk and thesis text and the
fast model classifies headline tone. If a model is busy or out of quota (429 or 5xx) it is retried once, then the
next model in line answers: main, fast, then any in `LLM_FALLBACK_MODELS`. Calls that take longer than 25 seconds
count as busy. If every configured model fails, Pollinations' keyless tier is tried once as a backup from a
different provider (at most one reply per 45 seconds). Without a key the app uses Pollinations, which allows one reply every 45 seconds per IP, so only the news
and thesis agents call it. If no model answers, every agent falls back to its rules, so a run always completes.
See `backend/.env.example` for Gemini and Groq settings.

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

## Deploy on Vercel (how the live site runs)

`vercel.json` deploys two services from this repo: `frontend/` (the static dashboard) and `backend/` (FastAPI as a
Python function), with `/api/*` routed to the backend. Neon Postgres stores runs, the activity log and LangGraph
checkpoints, because function instances share no disk.

Functions can't keep background threads alive, so with `VERCEL` set a new run is saved as `queued` and the browser
starts it with `POST /api/runs/{id}/advance`. That request stays open while the agents work (Hobby allows 300 s
per request) and the page polls for progress. A review works the same way. A run cut off by the time limit is marked
failed after six minutes, with a Try again button.

First-time setup with the Vercel CLI:

```bash
vercel link --yes --project researchdesk
vercel install neon --name researchdesk-db --billing-plan free_v3 -e production -e preview -e development
vercel env add LLM_API_KEY production --sensitive   # optional; plus LLM_BASE_URL, LLM_MODEL, LLM_MODEL_FAST
vercel deploy --prod
```

## Share it from your machine (no account)

```bash
docker build -t researchdesk .
docker run -d --name researchdesk --restart unless-stopped -p 8000:8000 -v researchdesk-data:/app/data researchdesk
cloudflared tunnel --url http://localhost:8000   # prints a public https://<words>.trycloudflare.com URL
```

The URL lives only while that machine is awake and the tunnel is running, and changes each time it restarts.

## Alternative: Render

1. Sign in at [render.com](https://render.com) with GitHub and allow access to this repository.
2. New, then Blueprint, pick this repository. Render reads `render.yaml`.
3. Optionally paste a Groq key into `LLM_API_KEY`, then deploy.

The free plan sleeps after 15 minutes without traffic, so the first request after that takes about a minute.
Its disk is not persistent, so set `DATABASE_URL` to a free Postgres (Neon or Supabase) to keep past runs.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/search?q=` | Find listings by company name or symbol |
| `POST` | `/api/runs` | Start a run: `{ticker, objective, timeframe}` |
| `POST` | `/api/runs/{id}/advance` | Run a queued run's agents (serverless hosting) |
| `GET` | `/api/runs` | List runs |
| `GET` | `/api/runs/{id}` | Run status, findings, thesis and activity log |
| `POST` | `/api/runs/{id}/review` | `{decision: approve, rerun or reject, note, agents, news_query, excluded_news, flags}` |
| `POST` | `/api/runs/{id}/approve` | Approve the final report |
| `GET` | `/api/runs/{id}/report.md` | Download the report as Markdown |
| `GET` | `/api/runs/{id}/report.pdf` | Download the report as a PDF |
| `WS` | `/api/runs/{id}/stream?after=` | Push the run's activity events, then its status (container deployment) |

## Secrets and configuration

Keys and connection strings live only in environment variables: Vercel project settings in production, an
untracked `.env` file locally. `.env*`, `.vercel` and the local data folder are git-ignored, and
`backend/.env.example` lists the variable names with empty values. Every push and pull request runs
[gitleaks](https://github.com/gitleaks/gitleaks) over the full history in CI, and GitHub push protection blocks
recognised tokens before they reach the repository. If a key is ever committed, rotate it at the provider first;
deleting the commit does not make it secret again.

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
