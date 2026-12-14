# Technical-trend agent

A fourth analyst that reads the last six months of daily closes the app already fetches and describes the price trend. It runs in parallel with the financial and news agents. Its figures are citable as `T1`, `T2` and so on, analysts can flag them or re-run the agent, and the risk register, thesis, Markdown report and PDF all use them.

The agent describes past prices only. It never forecasts, never recommends, and never fills in a price the provider did not return.

## 1. What existed before, and what this touches

This map of the existing implementation was made before any code was written.

| Layer | Existing piece | Change |
|---|---|---|
| Price data | `sources/market.py` `fetch_prices`: one year of adjusted daily closes from Yahoo Finance, cached 6 h by `_cached` | No new fetch. The cache becomes single-flight, so parallel agents asking for the same ticker trigger one request |
| Analysis | `analysis/financials.py` uses those closes for 1-year return, volatility and drawdown | Untouched. A new pure module, `analysis/trend.py`, does the six-month work |
| Graph | `graph.py`: `plan -> [financial ‖ news] -> risk -> request_review -> human_review -> thesis_report` | New `trend` node, new edges `plan -> trend` and `trend -> risk`, and a rerun route to `trend` |
| Shared state | `ResearchState` keys `financial`, `news`, `risk`, `thesis`, `reviews`, `rerun`… | New key `trend`. It is optional, so checkpoints written before it existed still load |
| Rules | `risk.build_register`, `thesis.build_signals`, `thesis.find_conflicts` | New optional `trend` argument. With no trend, output is identical to before (tested) |
| Prompts | Financial, news, risk and thesis prompts | New trend prompt. The risk prompt also receives the trend figures |
| Config | `config.py`, `LLM_PURPOSES` | `TREND_WINDOW_DAYS`, `TREND_MIN_POINTS`, and `trend` in the default model purposes |
| API | `GET /api/runs/{id}`, `POST …/review` (`Review.agents`, `Flag.id`) | `trend` field, `agents` accepts `"trend"`, flags accept `T` IDs, new `WS /api/runs/{id}/stream` |
| Events | `events` table, written by `_log(agent, kind, message, detail)` | New agent name `trend`. Its event kinds are the existing ones |
| Reports | `report.py` (Markdown), `report_pdf.py` | A "Price trend, six months" section, only when the run has a trend |
| Frontend | `lib/api.ts` types, `RunView`, `Workflow`, `Cite`, `Findings`, `ReviewPanel` | New `Trend.tsx`. The other components learn about `trend` and `T` citations |

## 2. Data flow

```
POST /api/runs ─► plan ─┬─► financial ──┐   fetch_prices(ticker)  ◄── one Yahoo request, shared via the cache
                        ├─► news ───────┼─► risk ─► request_review ─► human_review (pause)
                        └─► trend ──────┘     ▲                          │
                              │               │      approve ─► thesis_report ─► END
                              │               │      rerun ──► any of financial, news, trend ─┘
                              │               │      reject ─► END
                              ▼               │
   closes (1y) ─► validate ─► 182-day window ─► gaps, coverage, anomalies ─► indicators ─► label + strength ─► facts T1..Tn
                                                                                     │
                                                    model summary (optional) ─► check_summary ─► accepted, or rule summary
```

`trend_agent` writes only `state["trend"]`. The three parallel agents write disjoint keys, so no reducer is needed. LangGraph raises `InvalidUpdateError` if two parallel nodes write the same key without one, so that guard stays in place. `risk` has a separate edge from each analyst, which is what lets a re-run of just one of them flow on to `risk`. This is the same pattern the existing agents use.

## 3. The analysis (`backend/app/analysis/trend.py`)

Each step and threshold is a named constant and appears in the figure or note it produces.

1. **Validate.** Each point must be an object with an ISO date and a finite close above 0.
   - Rejected points are counted by reason: not a record, unreadable date, dated in the future, non-numeric close (`None`, text, `NaN`, booleans), zero or negative close, or a duplicate.
   - If two points disagree for the same date, both are dropped. There is no basis for choosing one.
   - Out-of-order input is sorted. Values are never changed.
2. **Window.** The window is the 182 calendar days ending at the last close (`TREND_WINDOW_DAYS`). Its end is the data's last date, not today, so results are reproducible.
3. **Data quality.** Each of the following is listed explicitly and makes the status `partial`:
   - gaps of 3 or more missing weekdays (a single market holiday is not a gap);
   - weekday coverage under 90%;
   - history starting more than 14 days after the window start;
   - malformed points;
   - a last close older than 7 days;
   - single-session moves above 40%, which are kept but flagged.
4. **Indicators**, computed only on closes that exist:

   | Figure | Needs |
   |---|---|
   | last close, change over the window, fitted trend, R², drawdown, distance from high | 20 closes |
   | RSI(14) | 15 closes |
   | 50-day average, last close against it | 50 closes |
   | change in the 50-day average over 20 sessions | 70 closes |

   - The trend is a least-squares fit of log price against calendar days, so a gap stretches the x-axis instead of being squeezed out.
   - An indicator without enough history goes into `missing` with the reason. It is never estimated.
5. **Classification.**
   - **Uptrend:** fitted trend above +10% a year, last close above the 50-day average, and that average rising.
   - **Downtrend:** the reverse.
   - **Sideways:** anything else.
   - A confirmation that could not be computed is skipped, and the note says so.
   - **Strength** comes from R²: 0.6 or above is strong, 0.3 or above is moderate, anything lower is weak.
6. **Status:**
   - `ok`: no notes.
   - `partial`: at least one note.
   - `unavailable`: no data, all points malformed, fewer than `TREND_MIN_POINTS` (20) closes in the window, or a fetch failure. An unavailable result has no facts and no label.

### Model summary and its guard

The model is asked for two sentences that cite `T` IDs and quote only numbers from the figures (prompt in `graph.trend_agent`). `check_summary` accepts the reply only if all of these hold:

- it is a JSON object;
- it has a non-empty summary of at most 700 characters;
- it cites at least one ID, and every cited ID exists;
- every number in it matches a displayed figure or a rule constant (within rounding);
- it does not contradict the rule-based label.

Otherwise the rule-based summary is used, and a `trend` `alert` event records why. The label and figures never come from the model.

## 4. Behaviour by case

| Case | What happens | What the user sees |
|---|---|---|
| Normal | `status: ok`, label, strength, 11 figures | Reading badge, summary with citations, chart with 20- and 50-day averages, flaggable figures |
| Short history (newly listed) | `partial`; indicators that need more closes are listed in `missing` | Caution note; "Not computed, not enough history: 50-day average (needs 50 closes, 40 available)" |
| Gaps | `partial`; each gap listed with dates and missing weekdays; no interpolation | Caution note naming the dates; the chart line breaks and a shaded band is labelled "no data" |
| Malformed provider data | Points dropped and counted by reason; the rest analysed | "3 price points were dropped as malformed: conflicting closes for one date (2); missing or non-numeric close (1)" |
| Provider error | `unavailable`. The exception goes to the server log only (it can carry request details) | "No trend reading for this run. The price history could not be loaded…" The thesis and risks do not use a trend |
| Malformed model output | Rule-based summary; `alert` event "Model summary rejected (summary quoted 87.3%, which is not one of the computed figures)" | Summary marked "Written from the stated rules" |
| Weak trend | Label kept, strength `weak`; the thesis gets only a neutral point | Badge drawn in neutral grey, not green or red |
| Parallel agents | One Yahoo request for both agents (single-flight cache); each agent writes its own state key | Workflow rail shows all three analysts working in parallel |
| Two reviews at once | `claim_run` lets one through; the other gets 409 | Unchanged |
| Run made before this change | `trend` is `null`; thesis, risks and reports behave exactly as before | No Trend section. The workflow step reads "Not part of this run" |

## 5. Contracts

### `GET /api/runs/{id}`: new optional `trend` field

Every existing field is unchanged. `trend` is `null` for older runs.

```json
{
  "status": "ok", "reason": null, "label": "uptrend", "strength": "moderate",
  "window": {"start": "2026-06-15", "end": "2026-12-14", "days": 182, "sessions": 125, "expected_sessions": 131, "coverage": 0.954},
  "gaps": [], "rejected": {}, "anomalies": [], "missing": [], "notes": [],
  "facts": [{"id": "T2", "key": "window_return", "label": "Price change over the window", "value": 0.2242, "unit": "pct",
             "period": "15 Jun 2026 to 14 Dec 2026", "basis": "computed", "formula": "last close / first close in the window - 1",
             "source": "Yahoo Finance daily closes, adjusted for splits and dividends",
             "url": "https://finance.yahoo.com/quote/TCS.NS/history", "retrieved_at": "2026-12-14T08:36:47+00:00"}],
  "metrics": {"window_return": 0.224215, "trend_annualised": 0.441483, "trend_fit": 0.442614},
  "series": [{"date": "2026-12-14", "close": 2618.4, "sma_20": 2542.68, "sma_50": 2432.94}],
  "summary": "Over the window the shares rose 22.4% [T2], the last close is 7.6% [T5] above its 50-day average …",
  "summary_by": "rules", "currency": "INR"
}
```

The sample above is from a live TCS run. `facts` and `series` are shortened to one entry each. The same run with 8 sessions removed and 3 bad points added reads:

```json
{
  "status": "partial", "label": "uptrend", "strength": "moderate",
  "gaps": [{"after": "2026-08-31", "before": "2026-09-11", "missing_weekdays": 8}],
  "rejected": {"missing or non-numeric close": 1, "conflicting closes for one date": 2},
  "notes": ["1 gap in the price history (8 weekdays with no close). Indicators use only the closes that exist; nothing is filled in.",
            "Closes exist for 88% of weekdays in the window (below 90%).",
            "3 price points were dropped as malformed: conflicting closes for one date (2); missing or non-numeric close (1)."]
}
```

An unavailable trend:

```json
{"status": "unavailable", "reason": "the price history could not be loaded from Yahoo Finance", "label": null, "strength": null, "facts": [], "series": [], "summary": "Trend analysis is unavailable: the price history could not be loaded from Yahoo Finance"}
```

### `POST /api/runs/{id}/review`

- `agents` now accepts `"trend"`: `{"decision": "rerun", "agents": ["trend"]}` re-runs only the trend agent, then risk.
- `flags[].id` now accepts `T` IDs (`^[FNRT]\d{1,3}$`). Flagging `T2` removes thesis points that cite it.
- Old bodies are still valid.

### `WS /api/runs/{id}/stream?after=<seq>`

Pushes the same events that `GET` returns, then the status, then closes:

```json
{"type": "event", "seq": 5, "run_id": "97ec337874", "at": "2026-12-14T08:36:46+00:00", "agent": "trend", "kind": "started", "message": "Reading the last 182 days of daily closes", "detail": null}
{"type": "event", "seq": 6, "agent": "trend", "kind": "done", "message": "Six-month trend: moderate uptrend from 125 daily closes (ok)", "detail": {"event": "trend_analysis_done", "status": "ok", "label": "uptrend"}}
{"type": "status", "status": "awaiting_review", "last_seq": 11}
```

An unknown run gets `{"type": "error", "message": "No research run with that ID."}` and close code 4404. The stream works in the container deployment. Vercel Functions cannot hold a WebSocket open, so the web app keeps polling `GET`, which returns the same events.

### Event trace of a live run (TCS)

```
1  orchestrator started  Received request for TCS.NS
2  orchestrator done     Planned research on Tata Consultancy Services Limited; financial, news and trend agents run in parallel
3  financial    started  Fetching income statement, balance sheet, cash flow and prices
4  news         started  Searching Google News and Yahoo Finance for "Tata Consultancy Services share"
5  trend        started  Reading the last 182 days of daily closes
6  trend        done     Six-month trend: moderate uptrend from 125 daily closes (ok)
7  financial    done     Computed 25 figures from 4 annual reports
8  news         done     Scored 16 stories; net tone +0.56
9  risk         started  Checking leverage, liquidity, cash flow, valuation, market and sentiment risks
10 risk         done     Risk register has 1 item
11 orchestrator review   Paused for analyst review of findings
```

Partial data adds `trend alert "Trend is based on partial data: …"`. A rejected model summary adds `trend alert "Model summary rejected (…); used the rule-based summary"`. A failure adds `trend alert "Trend analysis unavailable: …"`.

## 6. Interface

| State | Screenshot |
|---|---|
| Success, during review: figures can be flagged | ![success](technical-trend-agent/success-review.png) |
| Partial data: notes, gap band, broken line | ![partial](technical-trend-agent/partial.png) |
| Failure: no reading, nothing estimated | ![unavailable](technical-trend-agent/unavailable.png) |
| Workflow while reviewing; a run made before the agent | ![workflow](technical-trend-agent/workflow.png) ![old run](technical-trend-agent/old-run-workflow.png) |
| Citation preview for a trend figure | ![cite](technical-trend-agent/cite.png) |
| Completion: the trend as a cited thesis point | ![thesis](technical-trend-agent/completed-thesis.png) |

While the agents work, a "Price trend, six months" placeholder says the agent is reading six months of daily closes.

## 7. Files changed

| File | What changed |
|---|---|
| `backend/app/analysis/trend.py` (new) | `validate`, `analyse`, `unavailable`, indicators (`sma`, `rsi`, `log_fit`, `max_drawdown`), `rule_summary`, `check_summary`, `fid` |
| `backend/app/graph.py` | `trend_agent` node and its prompt, `ResearchState.trend`, `AGENTS`, edges, rerun route, `_known_ids`, trend facts in the risk prompt, trend passed to risk, thesis and exclusion recompute |
| `backend/app/analysis/risk.py` | `build_register(..., trend=None)`: downtrend risk (medium) and incomplete-history risk (low) |
| `backend/app/analysis/thesis.py` | `trend_signals`; `build_signals` and `find_conflicts` take an optional `trend`; three trend conflicts |
| `backend/app/sources/market.py` | `_cached` is single-flight per key; failures are not cached |
| `backend/app/main.py` | `trend` in the run payload, `Review.agents` and `Flag.id` widened, `WS /api/runs/{id}/stream`, `agents` in `/api/options` |
| `backend/app/config.py` | `TREND_WINDOW_DAYS`, `TREND_MIN_POINTS`, `trend` in the default `LLM_PURPOSES` |
| `backend/app/report.py`, `report_pdf.py` | Price-trend section and source note, only when present |
| `backend/tests/` | `conftest.py`, `prices.py`, `test_trend.py` (30 tests), `test_api.py` (22 tests) |
| `frontend/components/Trend.tsx` (new) | `TrendSection`, `TrendChart` |
| `frontend/lib/api.ts`, `lib/format.ts` | `Trend` type, `RunDetail.trend?`, `AgentName` adds `trend` |
| `frontend/components/RunView.tsx`, `Workflow.tsx`, `Cite.tsx`, `Findings.tsx`, `ReviewPanel.tsx` | Section and nav, parallel step and "Not part of this run", `T` citations and previews, shared `FactRow`, re-run option |

## 8. Trade-offs

- **The six months come from the one-year fetch.** The agent adds no network calls, and the trend and financial figures come from one snapshot. Its window ends at the data's last close, so the result is reproducible.
- **Rules decide, the model only narrates.** Labels must be explainable and testable. The model's sentence is checked against the figures, and a rejected one is logged rather than silently replaced.
- **Gaps stay gaps.** The fit uses calendar days, the chart breaks the line, and the moving averages are of the closes that exist. Interpolating would look smoother but would show prices that never traded.
- **Partial results are shown, not hidden.** A reading on 88% coverage is still useful when the notes say exactly what is missing. Only below 20 closes is there no reading at all.
- **Thresholds are simple and fixed** (10% a year, 20- and 50-day averages, RSI 14). They are easy to state and check; they are not tuned per stock.
- **The WebSocket is in the container deployment only.** Vercel's Python functions cannot keep a socket open, so the browser keeps polling. Both channels return the same event records.
- **No new reducer.** Disjoint state keys keep the parallel writes conflict-free and leave every existing key's merge behaviour unchanged.

## 9. Tests

```bash
cd backend && .venv/bin/python -m pytest -q          # expected: 69 passed
cd backend && .venv/bin/python -m pytest -q tests/test_trend.py tests/test_api.py   # expected: 52 passed
cd frontend && pnpm lint && pnpm build              # expected: no lint errors; static export builds
```

- **Unit tests (`test_trend.py`):** indicators against hand calculations, up/down/sideways labels, determinism, and that the input is never modified.
- **Negative tests:** every malformed-point reason, unusable input shapes, and each way a model summary can be rejected.
- **Boundary tests:** 19 and 20 closes, the 50- and 70-close indicator limits, a close exactly on the window start and the day before, a single holiday versus a gap, stale data, and price jumps.
- **Integration and API tests (`test_api.py`):** these use the real graph and API with providers stubbed.
  - the event order of the parallel agents;
  - flags on trend figures reaching the thesis and report;
  - partial data, provider failure (no leaked error text), and empty history;
  - malformed model output;
  - re-running only the trend agent;
  - invalid payloads (422);
  - an old checkpoint without `trend`.
- **Concurrency tests:** two simultaneous reviews (one 200, one 409), two simultaneous advances (the run starts once), two runs at once keeping their own trends, and one price fetch for many parallel callers.
- **WebSocket tests:** live push while a run works, resuming with `after`, and an unknown run (code 4404).

## 10. Checking existing ticker research

1. Run a known ticker, for example TCS or RELIANCE, and wait for review.
   - The workflow should show three analysts in parallel.
   - The Financials and News sections should show the same figures as before.
   - The new Price trend section should show a reading.
2. Compare the trend to the Financials chart: the change over the window should match the same six months of the one-year chart.
3. Flag `T2` and approve. The trend's thesis point should disappear, and the analyst review should record the flag.
4. Re-run only "Technical trend". The activity log should show the trend and risk agents run again, and the financial and news agents not.
5. Open a run made before this release. It should have no Trend section, the workflow should read "Not part of this run", and its report and PDF should download as before.
6. Download the PDF of a new run. It should have a "Price trend, six months" section with the T figures.
