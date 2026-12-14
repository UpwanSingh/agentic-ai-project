"""PDF export of a finished run, built from the same structured data as the Markdown export."""

from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from app.report import DISCLAIMER, TREND_STATUS, fmt_value, trend_reading

FONTS = Path(__file__).parent / "fonts"  # DejaVu Sans: covers ₹ and typographic quotes
INK, MUTED, ACCENT, RULE = (27, 31, 36), (95, 102, 112), (47, 60, 140), (201, 206, 219)
STANCE = {"bull": "Supporting points", "bear": "Cautionary points", "neutral": "Mixed signals"}


class _Report(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.title_text = title
        self.add_font("Sans", "", FONTS / "DejaVuSans.ttf")
        self.add_font("Sans", "B", FONTS / "DejaVuSans-Bold.ttf")
        self.set_margins(18, 16, 18)
        self.set_auto_page_break(True, margin=18)
        self.set_title(title)
        self.set_creator("ResearchDesk")

    def footer(self):
        self.set_y(-12)
        self.set_font("Sans", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 5, f"{self.title_text} · ResearchDesk · research support, not investment advice", align="L")
        self.cell(0, 5, f"Page {self.page_no()}/{{nb}}", align="R")

    def heading(self, text: str):
        if self.get_y() > self.h - 45:
            self.add_page()
        self.ln(3)
        self.set_font("Sans", "B", 12)
        self.set_text_color(*ACCENT)
        self.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*RULE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)

    def para(self, text: str, size: float = 9.5, color=INK, bold: bool = False):
        if not text:
            return
        self.set_font("Sans", "B" if bold else "", size)
        self.set_text_color(*color)
        self.multi_cell(0, size * 0.5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(1.2)

    def bullet(self, text: str, indent: float = 0):
        self.set_font("Sans", "", 9.5)
        self.set_text_color(*INK)
        self.set_x(self.l_margin + indent)
        self.cell(4, 4.75, "•")
        self.multi_cell(0, 4.75, text, align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(0.8)


def _cite(ids: list[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else ""


def render_pdf(state: dict) -> bytes:
    req, company = state["request"], state["company"]
    fin, news, risk, th = state.get("financial", {}), state.get("news", {}), state.get("risk", {}), state.get("thesis", {})
    cur = fin.get("currency")

    pdf = _Report(f"{company['name']} ({company['ticker']})")
    pdf.add_page()
    pdf.set_font("Sans", "B", 17)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 8, company["name"], align="L", new_x="LMARGIN", new_y="NEXT")
    sector = ", ".join(x for x in (company.get("sector"), company.get("industry")) if x)
    pdf.para(" · ".join(x for x in (company["ticker"], sector) if x), size=9, color=MUTED)
    pdf.para(f"Objective: {req['objective']}\nNews window: {req['timeframe']}\n"
             f"Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}", size=9, color=MUTED)

    pdf.heading("Investment thesis")
    pdf.para(th.get("summary", ""))
    for stance, label in STANCE.items():
        points = [s for s in th.get("signals", []) if s["stance"] == stance]
        if points:
            pdf.para(label, size=10, bold=True)
            for s in points:
                pdf.bullet(s["text"] + _cite(s["evidence"]))

    if th.get("conflicts"):
        pdf.heading("Where the agents disagree")
        for c in th["conflicts"]:
            pdf.para(c["title"], size=10, bold=True)
            for side in (c["a"], c["b"]):
                pdf.bullet(f"{side['agent'].title()}: {side['claim']}{_cite(side['evidence'])}")

    if th.get("questions"):
        pdf.heading("Questions to look into next")
        for q in th["questions"]:
            pdf.bullet(q)

    pdf.heading("Financials")
    pdf.para(fin.get("summary", ""))
    facts = fin.get("facts", [])
    if facts:
        pdf.set_font("Sans", "", 8.5)
        pdf.set_text_color(*INK)
        pdf.set_draw_color(*RULE)
        with pdf.table(col_widths=(10, 52, 26, 22, 64), line_height=4.6, padding=1.2, text_align="LEFT",
                       headings_style=FontFace(emphasis="BOLD", fill_color=(232, 235, 245))) as table:
            table.row(("ID", "Figure", "Value", "Period", "How it is calculated"))
            for f in facts:
                table.row((f["id"], f["label"], fmt_value(f["value"], f["unit"], cur), f["period"] or "",
                           f.get("formula") or f["basis"]))
        pdf.ln(2)

    trend = state.get("trend")
    if trend:
        tcur = trend.get("currency")
        pdf.heading("Price trend, six months")
        pdf.para(f"Reading: {trend_reading(trend)} ({TREND_STATUS.get(trend['status'], trend['status'])})", size=10, bold=True)
        pdf.para(trend.get("summary", ""))
        for n in trend.get("notes", []):
            pdf.bullet(n)
        for g in trend.get("gaps", []):
            pdf.bullet(f"No closes between {g['after']} and {g['before']} ({g['missing_weekdays']} weekdays)")
        if trend.get("facts"):
            pdf.set_font("Sans", "", 8.5)
            pdf.set_text_color(*INK)
            pdf.set_draw_color(*RULE)
            with pdf.table(col_widths=(10, 52, 26, 22, 64), line_height=4.6, padding=1.2, text_align="LEFT",
                           headings_style=FontFace(emphasis="BOLD", fill_color=(232, 235, 245))) as table:
                table.row(("ID", "Figure", "Value", "Period", "How it is calculated"))
                for f in trend["facts"]:
                    table.row((f["id"], f["label"], fmt_value(f["value"], f["unit"], tcur), f["period"] or "",
                               f.get("formula") or f["basis"]))
            pdf.ln(2)

    pdf.heading("Risks")
    pdf.para(risk.get("summary", ""))
    for r in risk.get("items", []):
        pdf.bullet(f"{r['id']} {r['title']} ({r['severity']} severity, {r['category'].lower()}): {r['detail']}{_cite(r['evidence'])}")
    if risk.get("challenges"):
        pdf.para("Challenges to the optimistic reading", size=10, bold=True)
        for ch in risk["challenges"]:
            pdf.bullet(ch["text"] + _cite(ch.get("evidence", [])))

    pdf.heading("News and sentiment")
    pdf.para(news.get("summary", ""))
    for n in news.get("items", []):
        status = "excluded by analyst" if n.get("excluded") else n["sentiment"]
        pdf.bullet(f"{n['id']} ({status}) {n['title']} — {n['publisher']}, {(n.get('published') or '')[:10]}")

    reviews = state.get("reviews", [])
    if reviews:
        pdf.heading("Analyst review")
        for r in reviews:
            note = f": “{r['note']}”" if r.get("note") else ""
            pdf.bullet(f"{r['at'][:16].replace('T', ' ')} UTC, {r['decision']}{note}")
            if r.get("excluded_news"):
                pdf.bullet(f"Excluded headlines: {', '.join(r['excluded_news'])}", indent=5)
            for f in r.get("flags", []):
                why = f": {f['note'].rstrip('.')}" if f.get("note") else ""
                pdf.bullet(f"Flagged {f['id']} as unreliable{why}; points relying on it were left out", indent=5)

    pdf.heading("Sources and limitations")
    retrieved = facts[0].get("retrieved_at", "n/a") if facts else "n/a"
    pdf.para(f"Financial statements and prices: Yahoo Finance, retrieved {retrieved}. Ratios are computed by the tool "
             "from reported line items; each figure's formula is listed above. News: Google News and Yahoo Finance; "
             "tone is classified from headlines only."
             + (" Price trend: Yahoo Finance daily closes; indicators use only the closes returned, and gaps are "
                "reported rather than filled." if trend else ""), size=8.5, color=MUTED)
    pdf.para(DISCLAIMER, size=8.5, color=MUTED)
    return bytes(pdf.output())
