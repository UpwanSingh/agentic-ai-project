# ResearchDesk UX plan: from prototype to research workspace

Status: implemented in the `ux-research-workspace` branch, except items marked *later*.

## Who uses it and what they need

The user is an analyst or finance student reviewing one company at a time. Their job has three phases, and
each has a different question:

| Phase | Question they are asking | What the UI must give them |
|---|---|---|
| Commission | "Which company, and is the symbol right?" | Find a company by name, confirm the exact listing before spending a run |
| Supervise | "What is happening, and how long will it take?" | Visible progress per agent, timings, a way to leave and come back |
| Validate | "Can I trust each piece of this?" | Inspect any figure in place, mark bad inputs, see what was missing |
| Consume | "What is the answer, and can I share it?" | Fast navigation of a long report, a clean printable/PDF version, a clear audit record |

## What is wrong today (from the Phase 0 screenshots)

1. **Commissioning is guesswork.** You must know the NSE symbol. Typing "Tata Motors" fails; nothing confirms the
   company before the run starts.
2. **Waiting is opaque.** For 10 to 30 seconds the main column says "gathering data" and nothing else. No elapsed time,
   no per-agent timing, no sense of what will appear.
3. **Validation is all-or-nothing.** The review step only offers approve, re-run or reject for the whole run. An analyst
   who spots one irrelevant headline or one suspicious figure has no way to say so. Professional review tools work at the
   level of individual evidence.
4. **Citations break reading.** Clicking `F9` scrolls far away to the table; there is no way to peek at a figure and keep
   reading the thesis.
5. **The report is one long scroll.** Thesis, 25 figures, risks and 16 headlines with no in-page navigation.
6. **Financials show one year.** The statements cover four years, but only the latest is visible, so trends are hidden.
   The price chart cannot be read at a specific date.
7. **Gaps are silent.** When a ratio is not reported (common for banks) it simply disappears. A reviewer cannot tell
   "not computed" from "fine".
8. **No sources page.** Provenance is per row only; there is no bibliography to check or cite.
9. **No output fit to share.** Markdown download only; printing the page prints the whole app chrome.
10. **The runs list does not scale.** No search, no filter, no indication of what each run concluded.
11. **Background tabs are blind.** When a run pauses for review in another tab, nothing signals it.
12. **Dead ends.** A failed run offers only "start a new run" and loses the ticker and objective.

## Principles

- **Evidence first, in place.** Any number can be inspected where it is mentioned.
- **The human edits evidence, not just verdicts.** Review acts on individual items and those decisions flow into the thesis
  and the audit trail.
- **Show the gaps.** Missing data is listed, never silently dropped.
- **Calm by default.** Keep the existing visual system (cool paper, indigo, Schibsted Grotesk and Source Serif). New
  features reuse it and add no new decoration.
- **Every state has a next step.** Loading, empty, failed and finished states each say what to do.

## Plan

### 1. Commission: find the right company
- **Company search in the composer.** Typing a name or symbol shows matching listings (name, symbol, exchange) from Yahoo
  search. Fully keyboard operable (ARIA combobox: arrows, Enter, Escape). NSE listings first, then BSE.
- Selecting a result fills the exact symbol, so the run never starts on a guessed ticker.
- Backend: `GET /api/search?q=` returning equity listings, cached.

### 2. Supervise: make progress legible
- **Per-agent timings** in the workflow rail ("Done in 4.2 s") and a live elapsed timer while agents work.
- **Section placeholders** while running: the report's sections appear immediately as quiet outlines that fill in, so the
  user learns the shape of the result while waiting.
- **Tab title reflects state**: "Review needed: TCS", "Report ready: TCS", so a background tab signals when it needs you.

### 3. Validate: evidence-level review
- During review, each headline gets **Exclude** (irrelevant or duplicate) and each figure gets **Flag** with a short reason.
- The review panel summarises the draft ("2 headlines excluded, 1 figure flagged") before you approve.
- On approval the backend **recomputes sentiment and the risk register without excluded headlines**, and **drops any thesis
  point that relies on a flagged figure**. Flags and exclusions are written to the audit log, passed to the thesis writer
  and listed in the report.
- Re-run keeps working as before; reject still ends the run.

### 4. Read: navigation and in-place inspection
- **Sticky section bar** (Thesis, Financials, Risks, News, Sources) with the current section highlighted while scrolling.
- **Citation previews.** Hovering or focusing a citation shows the figure's value, period, formula and source, or the
  headline and publisher, or the risk and its severity. "Show in table" still jumps to the row.

### 5. Financial depth
- **Four-year trend table**: revenue, net profit, operating margin, net margin and free cash flow by fiscal year, with a
  small inline bar per cell so direction is visible at a glance.
- **Readable price chart**: hover or arrow keys move a crosshair showing date and close; 52-week high and low are marked.

### 6. Trust: coverage and sources
- **Data coverage** line in Financials: "21 of 25 figures available", with the missing ones named (and, for banks, why).
- **Sources section**: every distinct source with what was taken from it and when, plus all news links.
- **Data freshness** in the page header: when statements and prices were retrieved.

### 7. Share
- **Print and PDF**: a print stylesheet that drops the app chrome, review controls and rail, keeps the report, and shows
  link targets. A "Save as PDF" button opens the print dialog.
- Markdown export stays and now includes analyst flags and exclusions.

### 8. Manage runs
- Runs table gets **search** (company, symbol, objective), **status filter**, and an **outcome column** showing each
  finished run's supporting/cautionary balance and number of disagreements.
- **Run again** on any run (and **Try again** on a failed one) starts a fresh run with the same symbol, objective and window.

### Later
- Side-by-side comparison of two runs of the same company (what changed between dates).
- Comment threads on individual findings and multi-user review with assignments.
- Saved watchlists and scheduled re-runs.
- Accounts and permissions (needs auth and a persistent database, Phase 1).

## How we will know it worked

- A first-time user can start a run from a company name without knowing the symbol.
- A reviewer can exclude a headline and see the sentiment and thesis change after approval.
- Any figure cited in the thesis can be inspected without leaving the paragraph.
- The printed report fits on paper with no app chrome.
- Keyboard-only use works for search, citations, review and the chart.
