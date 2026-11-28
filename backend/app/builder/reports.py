"""What Reports needs beyond the plain coverage grid (round 4, phase B).

Three things the page asks for that the grid alone cannot answer:

* **Why a cell says what it says.** Clicking a course/outcome cell has to show
  which learning outcomes map to that program outcome, how strongly, which
  assessments measure them and what share of the grade those carry. All of it
  is in the syllabus already; this gathers it per cell.
* **Where the question bank is thin.** Approved questions counted by learning
  outcome and by week, so a coordinator can see which outcomes have nothing
  written for them yet.
* **Something to hand to a review.** The same coverage as a CSV and a PDF.

Nothing here writes. The only side effect is the audit record the export route
makes, which is its own concern.
"""

from __future__ import annotations

import csv
import io
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.drafts.bloom import LEVELS
from app.extraction.normalize import label_key
from app.extraction.schema import ExtractedSyllabus
from app.models import CourseVersion, Item, Program
from app.services.course_versions import coverage as course_coverage

from .program import coverage as program_coverage

STRENGTH_WORD = {"high": "Strongly", "medium": "Partly", "low": "Lightly"}
RANK = {"high": 3, "medium": 2, "low": 1}


# --------------------------------------------------------------------------- #
# Terms that actually exist
# --------------------------------------------------------------------------- #

def terms(db: Session) -> list[str]:
    """The terms with a confirmed syllabus in them, newest first.

    The page used to ask for a term in a free-text box, which meant guessing
    the exact wording. These are the only answers that can match.
    """
    rows = {t for (t,) in db.execute(
        select(CourseVersion.term).where(CourseVersion.status == "locked", CourseVersion.term.is_not(None))) if t}
    return sorted(rows, key=_term_order, reverse=True)


_SEASON = {"spring": 1, "summer": 2, "fall": 3, "autumn": 3, "winter": 4}


def _term_order(term: str) -> tuple[int, int]:
    import re

    m = re.search(r"(spring|summer|fall|autumn|winter)\D*(\d{4})", term, re.I)
    return (int(m.group(2)), _SEASON.get(m.group(1).lower(), 0)) if m else (0, 0)


# --------------------------------------------------------------------------- #
# Program coverage, with enough in each cell to explain itself
# --------------------------------------------------------------------------- #

def program_detail(db: Session, program_id: int, term: str | None) -> dict:
    """The coverage grid, plus what each cell is made of and a total per outcome."""
    cov = program_coverage(db, program_id, term)
    prog = db.get(Program, program_id)
    key = label_key(prog.code_or_name) if prog else ""

    by_cv = {cv.id: cv for cv in db.scalars(
        select(CourseVersion).where(CourseVersion.id.in_([c["course_version_id"] for c in cov["courses"]])))}

    for course in cov["courses"]:
        cv = by_cv.get(course["course_version_id"])
        if cv is None:
            continue
        rec = ExtractedSyllabus.model_validate(cv.record)
        clo_text = {c.number: c.text for c in rec.clos}
        weights = _clo_weights(cv)
        block = next((p for p in rec.programs if label_key(p.name) == key), None)
        plo_text = {p.number: p.text for p in (block.plos if block else [])}
        for plo, cell in course["cells"].items():
            clos = sorted(set(cell["clos"]))
            assessments: dict[str, float] = {}
            for n in clos:
                for name, share in weights.get(n, {}).items():
                    assessments[name] = assessments.get(name, 0.0) + share
            cell["outcomes"] = [{"number": n, "text": clo_text.get(n, ""),
                                 "weight_pct": round(sum(weights.get(n, {}).values()), 1)} for n in clos]
            cell["assessments"] = [{"name": name, "weight_pct": round(share, 1)}
                                   for name, share in sorted(assessments.items(), key=lambda kv: -kv[1])]
            cell["addressed"] = int(plo) in course["addressed"]
            cell["strength_word"] = STRENGTH_WORD.get(cell["strength"] or "", "")
            cell["program_outcome_text"] = plo_text.get(int(plo), "")

    # "3 courses · strongest Strongly", per program outcome.
    totals = []
    for plo in cov["plos"]:
        n = str(plo["number"])
        hits = [c["cells"][n] for c in cov["courses"] if n in c["cells"]]
        best = max((h["strength"] for h in hits if h["strength"]), key=lambda s: RANK[s], default=None)
        totals.append({
            "number": plo["number"],
            "courses": len(hits),
            "strongest": best,
            "strongest_word": STRENGTH_WORD.get(best or "", ""),
            "addressed_by": sum(1 for c in cov["courses"] if plo["number"] in c["addressed"]),
        })
    cov["totals"] = totals
    cov["terms"] = terms(db)
    return cov


def _clo_weights(cv: CourseVersion) -> dict[int, dict[str, float]]:
    """Grade share each assessment gives each learning outcome, as the course
    coverage report already estimates it."""
    out: dict[int, dict[str, float]] = {}
    report = course_coverage(cv)
    for row in report.get("clos", []):
        share = (row.get("weight_pct") or 0) / max(1, len(row.get("assessments") or []))
        out[row["number"]] = {name: share for name in (row.get("assessments") or [])}
    return out


# --------------------------------------------------------------------------- #
# Where the question bank is thin
# --------------------------------------------------------------------------- #

def question_coverage(db: Session, cv: CourseVersion) -> dict:
    """Approved questions counted by learning outcome and by week.

    A coordinator looking at one course wants to know where there is nothing
    written yet, and the quickest honest answer is a count with the empty rows
    left in rather than filtered out.
    """
    rec = ExtractedSyllabus.model_validate(cv.record)
    items = list(db.scalars(select(Item).where(Item.course_version_id == cv.id, Item.status == "approved")))

    by_clo: dict[int, list[Item]] = {c.number: [] for c in rec.clos}
    by_week: dict[int, int] = {w.week_no: 0 for w in rec.weekly}
    for it in items:
        for n in it.clo_ids or []:
            if n in by_clo:
                by_clo[n].append(it)
        if it.week_no in by_week:
            by_week[it.week_no] += 1

    outcomes = []
    for c in rec.clos:
        mine = by_clo[c.number]
        levels = Counter(i.bloom_level for i in mine if i.bloom_level)
        outcomes.append({
            "number": c.number,
            "text": c.text,
            "questions": len(mine),
            # Lowest level first, so the mix reads the way Bloom is taught.
            "levels": [{"level": lv, "count": levels[lv]} for lv in LEVELS if levels.get(lv)],
            "types": [{"type": t, "count": n} for t, n in sorted(Counter(i.type for i in mine).items())],
        })

    weeks = [{"week_no": w.week_no, "topics": w.topics, "questions": by_week[w.week_no]} for w in rec.weekly]
    return {
        "course_version_id": cv.id,
        "approved": len(items),
        "outcomes": outcomes,
        "weeks": weeks,
        "gaps": {
            "outcomes": [o["number"] for o in outcomes if o["questions"] == 0],
            "weeks": [w["week_no"] for w in weeks if w["questions"] == 0],
        },
    }


# --------------------------------------------------------------------------- #
# Something to hand to a review
# --------------------------------------------------------------------------- #

def _short(strength: str | None) -> str:
    return {"high": "H", "medium": "M", "low": "L"}.get(strength or "", "")


def coverage_csv(cov: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    plos = [p["number"] for p in cov["plos"]]
    w.writerow([f"Program coverage: {cov['program']}"])
    w.writerow([f"Term: {cov['term'] or 'all terms'}"])
    w.writerow([])
    w.writerow(["Course", "Title", "Term", *[f"Outcome {n}" for n in plos]])
    for c in cov["courses"]:
        marks = []
        for n in plos:
            cell = c["cells"].get(str(n))
            tick = " (addressed)" if n in c["addressed"] else ""
            marks.append((_short(cell["strength"]) if cell else "") + tick)
        w.writerow([c["code"] or "", c["title"] or "", c["term"] or "", *marks])
    w.writerow([])
    w.writerow(["Outcome", "Courses covering it", "Strongest", "Marked addressed by"])
    for t in cov.get("totals", []):
        w.writerow([t["number"], t["courses"], _short(t["strongest"]), t["addressed_by"]])
    w.writerow([])
    w.writerow(["Not covered by any course", ", ".join(str(n) for n in cov["uncovered"]) or "none"])
    w.writerow([])
    w.writerow(["Outcome", "How each syllabus words it", "Courses"])
    for p in cov["plos"]:
        for wording in p["wordings"]:
            w.writerow([p["number"], wording["text"], ", ".join(wording["courses"])])
    w.writerow([])
    w.writerow(["H = strongly, M = partly, L = lightly. 'Addressed' is the syllabus's own tick."])
    return buf.getvalue().encode("utf-8-sig")


def coverage_pdf(cov: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    def esc(s: str) -> str:
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    st = getSampleStyleSheet()
    buf = io.BytesIO()
    title = f"Program coverage: {cov['program']}"
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm, title=title)
    plos = [p["number"] for p in cov["plos"]]

    flow = [Paragraph(esc(title), st["Title"]),
            Paragraph(esc(f"Term: {cov['term'] or 'all terms'}"), st["Heading2"]),
            Spacer(1, 8)]

    head = ["Course", *[f"Outcome {n}" for n in plos]]
    rows = [head]
    for c in cov["courses"]:
        marks = []
        for n in plos:
            cell = c["cells"].get(str(n))
            marks.append((_short(cell["strength"]) if cell else "-") + ("✓" if n in c["addressed"] else ""))
        rows.append([f"{c['code'] or ''}\n{c['term'] or ''}", *marks])
    if len(rows) == 1:
        rows.append(["No confirmed syllabuses", *["" for _ in plos]])
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D5DD")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F4F7")),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    flow += [table, Spacer(1, 10)]

    flow.append(Paragraph("Per outcome", st["Heading3"]))
    totals = [["Outcome", "Courses covering it", "Strongest", "Marked addressed by"]]
    totals += [[t["number"], t["courses"], _short(t["strongest"]) or "-", t["addressed_by"]]
               for t in cov.get("totals", [])]
    t2 = Table(totals, repeatRows=1, colWidths=[3 * cm, 5 * cm, 4 * cm, 5 * cm])
    t2.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D5DD")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F4F7")),
                            ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    flow += [t2, Spacer(1, 10)]

    uncovered = ", ".join(str(n) for n in cov["uncovered"]) or "none"
    flow += [Paragraph(f"Not covered by any course: {esc(uncovered)}", st["BodyText"]), Spacer(1, 10),
             Paragraph("How each syllabus words these outcomes", st["Heading3"])]
    for p in cov["plos"]:
        flow.append(Paragraph(f"<b>Outcome {p['number']}</b>", st["BodyText"]))
        for wording in p["wordings"]:
            flow.append(Paragraph(esc(f"{wording['text']}  — {', '.join(wording['courses'])}"), st["BodyText"]))
        flow.append(Spacer(1, 4))
    flow += [Spacer(1, 8),
             Paragraph("H = strongly, M = partly, L = lightly. A tick is the syllabus's own "
                       "'addressed' mark.", st["BodyText"])]
    doc.build(flow)
    return buf.getvalue()


__all__ = ["coverage_csv", "coverage_pdf", "program_detail", "question_coverage", "terms"]
