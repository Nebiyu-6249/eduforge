"""Built-in metrics for the project team (plan 2.11; gate 2 in 14.3).

This page is the evidence that the drafts are good enough to put in front of
faculty, so it has to be honest first and flattering never:

* a gate counts as met only when there is enough evidence to mean anything,
  which is both a light-edit rate and a minimum number of approved drafts;
* every percentage is shown with the sample it came from;
* drafts made by the demo seed are left out unless asked for, because they
  were approved by a script and would otherwise make every rate look perfect;
* every number can be opened to see the items behind it.

Speed matters here: the page used to take about nine seconds on the live data
because every item was measured once per grouping and its revisions and events
were fetched one query at a time. Each item is measured exactly once, from
rows loaded in bulk, and the groupings only add numbers up. The filters are
applied in SQL.
"""

from __future__ import annotations

import csv
import difflib
import io
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .config import get_settings
from .drafts.quality import CHECK_LABELS, HARD_CHECKS, Draft, item_text
from .models import (
    Course,
    CourseVersion,
    Item,
    LLMCall,
    ResponseScore,
    SolvabilityCheck,
    ValidationFlag,
)

LIGHT_EDIT = 0.2  # the team must fix this before the pilot starts (plan 14.3 gate 2)

# The seed script stamps what it makes, so a demo run never flatters the gate.
DEMO_MARKERS = ("demo",)


@dataclass
class Filters:
    course: str | None = None
    item_type: str | None = None
    prompt_version: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    include_demo: bool = False

    def as_dict(self) -> dict:
        return {"course": self.course, "item_type": self.item_type, "prompt_version": self.prompt_version,
                "since": self.since.isoformat() if self.since else None,
                "until": self.until.isoformat() if self.until else None,
                "include_demo": self.include_demo}


def _text(body: dict | None, key: dict | None, item_type: str) -> str:
    return item_text(Draft(item_type, {}, body or {}, key, None)) + "\n" + str(key or "")


def edit_size(item: Item) -> float | None:
    """How much faculty changed the model's draft before approval (0..1).

    An approved item with no revision at all was never edited, so it counts as
    untouched. Returning None here used to drop it from the light-edit
    denominator, which flattered the rate.
    """
    revs = item.revisions
    if not revs:
        return 0.0 if item.status == "approved" else None
    original = next((r for r in revs if r.source == "model"), revs[0])
    a = _text(original.body_json, original.answer_key_json, item.type)
    b = _text(item.body_json, item.answer_key_json, item.type)
    return round(1 - difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 3)


@dataclass
class Measured:
    """Everything the summaries need from one item, worked out once."""

    item_id: int
    type: str
    course: str
    course_version_id: int
    prompt_version: str
    status: str
    created_at: datetime
    demo: bool
    edit_size: float | None
    hours_to_review: float | None
    reasons: list[tuple[str, int]] = field(default_factory=list)  # (note, item id)
    checks: list[tuple[str, str]] = field(default_factory=list)   # (check, outcome)
    approved_despite: list[str] = field(default_factory=list)     # checks that warned or failed anyway


def _measure(item: Item, course_code: str) -> Measured:
    first: datetime | None = None
    reasons: list[tuple[str, int]] = []
    for e in item.events:
        if first is None and e.action in {"approve", "reject", "regenerate"}:
            first = e.at
        if e.action in {"reject", "regenerate"} and e.notes:
            reasons.append((e.notes, item.id))
    checks = [(s.check, s.outcome) for s in item.scores]
    despite = [c for c, o in checks if o in {"warn", "fail"}] if item.status == "approved" else []
    return Measured(
        item_id=item.id,
        type=item.type,
        course=course_code,
        course_version_id=item.course_version_id,
        prompt_version=item.prompt_version,
        status=item.status,
        created_at=item.created_at,
        demo=item.model in DEMO_MARKERS or item.prompt_version in DEMO_MARKERS,
        edit_size=edit_size(item) if item.status == "approved" else None,
        hours_to_review=(first - item.created_at).total_seconds() / 3600 if first else None,
        reasons=reasons,
        checks=checks,
        approved_despite=despite,
    )


def _pct(hits: int, total: int) -> dict:
    """A rate that always carries the sample it came from."""
    return {"rate": round(hits / total, 3) if total else None, "of": total, "n": hits}


def _summarise(rows: list[Measured]) -> dict:
    approved = [r for r in rows if r.status == "approved"]
    rejected = [r for r in rows if r.status == "rejected"]
    decided = len(approved) + len(rejected)
    sizes = [r.edit_size for r in approved if r.edit_size is not None]
    hours = [r.hours_to_review for r in rows if r.hours_to_review is not None]
    light = sum(1 for s in sizes if s <= LIGHT_EDIT)
    return {
        "drafts": len(rows),
        "approved": len(approved),
        "rejected": len(rejected),
        "pending": len(rows) - decided,
        "approval": _pct(len(approved), decided),
        "light_edit": _pct(light, len(sizes)),
        "median_edit_size": round(statistics.median(sizes), 3) if sizes else None,
        "median_hours_to_review": round(statistics.median(hours), 2) if hours else None,
        "item_ids": [r.item_id for r in rows],
        "approved_ids": [r.item_id for r in approved],
        "rejected_ids": [r.item_id for r in rejected],
    }


# --------------------------------------------------------------------------- #

def measure_all(db: Session, f: Filters) -> list[Measured]:
    """Every item that passes the filters, measured once, from bulk loads."""
    q = (select(Item, Course.code)
         .join(CourseVersion, Item.course_version_id == CourseVersion.id)
         .join(Course, CourseVersion.course_id == Course.id)
         .options(selectinload(Item.revisions), selectinload(Item.events), selectinload(Item.scores)))
    if f.course:
        q = q.where(Course.code == f.course)
    if f.item_type:
        q = q.where(Item.type == f.item_type)
    if f.prompt_version:
        q = q.where(Item.prompt_version == f.prompt_version)
    if f.since:
        q = q.where(Item.created_at >= f.since)
    if f.until:
        q = q.where(Item.created_at <= f.until)
    if not f.include_demo:
        q = q.where(Item.model.not_in(DEMO_MARKERS))
    return [_measure(item, code) for item, code in db.execute(q).all()]


def choices(db: Session) -> dict:
    """What the filters can be set to, from what is actually there."""
    rows = db.execute(
        select(Course.code, Item.type, Item.prompt_version)
        .join(CourseVersion, Item.course_version_id == CourseVersion.id)
        .join(Course, CourseVersion.course_id == Course.id)).all()
    return {
        "courses": sorted({c for c, _, _ in rows if c}),
        "types": sorted({t for _, t, _ in rows if t}),
        "prompt_versions": sorted({p for _, _, p in rows if p}),
    }


def _gate2(overall: dict) -> dict:
    """Met only with both a good rate and enough drafts to believe it."""
    need = get_settings().gate2_min_approved
    approved = overall["approved"]
    rate = overall["light_edit"]["rate"]
    enough = approved >= need
    met = bool(enough and rate is not None and rate >= 0.7)
    if not enough:
        say = f"Not enough data yet: {approved} of {need} approved drafts needed"
    elif rate is None:
        say = "Nothing measurable yet"
    else:
        say = f"{round(rate * 100)}% of {overall['light_edit']['of']} approved drafts needed only light edits"
    return {"met": met, "enough_data": enough, "needed": need, "approved": approved,
            "light_edit": overall["light_edit"], "say": say, "target": 0.7, "threshold": LIGHT_EDIT}


def _checks_section(rows: list[Measured]) -> dict:
    """Pass, warning and fail per automatic check, and what was approved anyway."""
    by_check: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        for check, outcome in r.checks:
            by_check[check][outcome] += 1
    checks = []
    for check, counts in sorted(by_check.items()):
        ran = counts["pass"] + counts["warn"] + counts["fail"]
        checks.append({
            "check": check, "label": CHECK_LABELS.get(check, check), "hard": check in HARD_CHECKS,
            "ran": ran, "skipped": counts["skipped"],
            "pass": _pct(counts["pass"], ran), "warn": _pct(counts["warn"], ran), "fail": _pct(counts["fail"], ran),
        })
    despite = [{"item_id": r.item_id, "course": r.course, "type": r.type, "checks": sorted(set(r.approved_despite))}
               for r in rows if r.approved_despite]
    return {"checks": checks, "approved_despite": despite,
            "approved_despite_rate": _pct(len(despite), sum(1 for r in rows if r.status == "approved"))}


def _solvability(db: Session, ids: set[int]) -> dict:
    if not ids:
        return {"verdicts": [], "items": []}
    rows = list(db.scalars(select(SolvabilityCheck).where(SolvabilityCheck.item_id.in_(ids))))
    counts = Counter(r.verdict for r in rows)
    return {
        "verdicts": [{"verdict": v, "count": n, "item_ids": [r.item_id for r in rows if r.verdict == v]}
                     for v, n in sorted(counts.items())],
        "items": len({r.item_id for r in rows}),
    }


def _extraction(db: Session) -> dict:
    """What the syllabus checker found, and what teachers did about it."""
    flags = list(db.scalars(select(ValidationFlag)))
    per_syllabus = Counter(f.course_version_id for f in flags)
    rules: dict[str, Counter] = defaultdict(Counter)
    for f in flags:
        state = "fixed" if f.status == "cleared" or f.resolution == "corrected" else (
            "kept" if f.status != "open" else "open")
        rules[f.rule_id][state] += 1
    notes = Counter(f.resolution_note.strip() for f in flags
                    if f.status != "open" and f.resolution != "corrected" and f.resolution_note)
    return {
        "syllabuses": len(per_syllabus),
        "findings": len(flags),
        "median_per_syllabus": round(statistics.median(per_syllabus.values()), 1) if per_syllabus else None,
        "rules": [{"rule_id": r, "fixed": c["fixed"], "kept": c["kept"], "open": c["open"],
                   "total": sum(c.values())} for r, c in sorted(rules.items())],
        "common_reasons": [{"reason": t, "count": n} for t, n in notes.most_common(10)],
    }


def _ai_usage(db: Session, f: Filters) -> dict:
    q = select(LLMCall)
    if f.since:
        q = q.where(LLMCall.at >= f.since)
    if f.until:
        q = q.where(LLMCall.at <= f.until)
    calls = list(db.scalars(q))
    if not calls:
        return {"calls": 0, "per_day": [], "errors": _pct(0, 0), "median_ms": None, "p95_ms": None,
                "tokens_by_model": [], "tokens_by_prompt": []}
    per_day: Counter = Counter(c.at.date().isoformat() for c in calls)
    good = [c.latency_ms for c in calls if c.ok and c.latency_ms is not None]
    good.sort()
    by_model: dict[str, int] = defaultdict(int)
    by_prompt: dict[str, int] = defaultdict(int)
    for c in calls:
        used = (c.prompt_tokens or 0) + (c.completion_tokens or 0)
        by_model[f"{c.provider}:{c.model}"] += used
        by_prompt[c.prompt_id] += used
    return {
        "calls": len(calls),
        "per_day": [{"date": d, "count": n} for d, n in sorted(per_day.items())],
        "errors": _pct(sum(1 for c in calls if not c.ok), len(calls)),
        "median_ms": int(statistics.median(good)) if good else None,
        "p95_ms": int(good[min(len(good) - 1, int(len(good) * 0.95))]) if good else None,
        "tokens_by_model": [{"model": k, "tokens": v} for k, v in sorted(by_model.items(), key=lambda kv: -kv[1])],
        "tokens_by_prompt": [{"prompt": k, "tokens": v} for k, v in sorted(by_prompt.items(), key=lambda kv: -kv[1])],
    }


def _marking(db: Session) -> dict:
    """How close the suggested marks were to the ones faculty confirmed."""
    if not get_settings().grading_enabled:
        return {"enabled": False}
    scores = list(db.scalars(select(ResponseScore).where(ResponseScore.confirmed_points.is_not(None),
                                                         ResponseScore.suggested_points.is_not(None))))
    if not scores:
        return {"enabled": True, "confirmed": 0, "agreement": _pct(0, 0), "mean_abs_diff": None, "reasons": []}
    diffs = [abs((s.confirmed_points or 0) - (s.suggested_points or 0)) for s in scores]
    same = sum(1 for d in diffs if d < 1e-6)
    reasons = Counter(s.override_reason.strip() for s in scores if s.override_reason)
    return {
        "enabled": True,
        "confirmed": len(scores),
        "agreement": _pct(same, len(scores)),
        "mean_abs_diff": round(sum(diffs) / len(diffs), 3),
        "reasons": [{"reason": t, "count": n} for t, n in reasons.most_common(10)],
    }


def compute(db: Session, f: Filters | None = None) -> dict:
    f = f or Filters()
    measured = measure_all(db, f)

    groups: dict[tuple[str, str, str], list[Measured]] = defaultdict(list)
    by_type_rows: dict[str, list[Measured]] = defaultdict(list)
    by_version_rows: dict[str, list[Measured]] = defaultdict(list)
    for r in measured:
        groups[(r.type, r.course, r.prompt_version)].append(r)
        by_type_rows[r.type].append(r)
        by_version_rows[r.prompt_version].append(r)

    overall = _summarise(measured)
    sizes = sorted(r.edit_size for r in measured if r.status == "approved" and r.edit_size is not None)
    buckets = [0.0, 0.05, 0.2, 0.5, 1.01]
    histogram = [{"from": buckets[i], "to": buckets[i + 1],
                  "count": sum(1 for s in sizes if buckets[i] <= s < buckets[i + 1])}
                 for i in range(len(buckets) - 1)]
    reasons = [{"reason": note, "item_id": iid} for r in measured for note, iid in r.reasons]

    return {
        "filters": f.as_dict(),
        "choices": choices(db),
        "light_edit_threshold": LIGHT_EDIT,
        "demo_excluded": not f.include_demo,
        "gate2": _gate2(overall),
        "overall": overall,
        "edit_size_histogram": histogram,
        "by_type": {t: _summarise(rows) for t, rows in sorted(by_type_rows.items())},
        "by_prompt_version": {v: _summarise(rows) for v, rows in sorted(by_version_rows.items())},
        "by_group": [{"type": t, "course": c, "prompt_version": pv, **_summarise(rows)}
                     for (t, c, pv), rows in sorted(groups.items())],
        "automatic_checks": _checks_section(measured),
        "solvability": _solvability(db, {r.item_id for r in measured}),
        "extraction": _extraction(db),
        "ai_usage": _ai_usage(db, f),
        "marking": _marking(db),
        "rejection_reasons": reasons[-30:],
    }


def to_csv(data: dict) -> bytes:
    """The filtered view as one file, so it can go in a report."""
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    f = data["filters"]
    w.writerow(["EduForge team metrics"])
    w.writerow(["Filters", f"course={f['course'] or 'all'}", f"type={f['item_type'] or 'all'}",
                f"prompt={f['prompt_version'] or 'all'}", f"from={f['since'] or 'any'}",
                f"to={f['until'] or 'any'}", f"demo data={'included' if f['include_demo'] else 'excluded'}"])
    w.writerow([])
    g = data["gate2"]
    w.writerow(["Gate 2", "met" if g["met"] else "not met", g["say"]])
    w.writerow([])
    w.writerow(["Type", "Course", "Prompt version", "Drafts", "Approved", "Rejected", "Pending",
                "Approval rate", "Approval sample", "Light-edit rate", "Light-edit sample",
                "Median edit size", "Median hours to review"])
    for row in data["by_group"]:
        w.writerow([row["type"], row["course"], row["prompt_version"], row["drafts"], row["approved"],
                    row["rejected"], row["pending"], row["approval"]["rate"], row["approval"]["of"],
                    row["light_edit"]["rate"], row["light_edit"]["of"], row["median_edit_size"],
                    row["median_hours_to_review"]])
    w.writerow([])
    w.writerow(["Check", "Ran", "Pass", "Warn", "Fail"])
    for c in data["automatic_checks"]["checks"]:
        w.writerow([c["label"], c["ran"], c["pass"]["n"], c["warn"]["n"], c["fail"]["n"]])
    w.writerow([])
    w.writerow(["Rule", "Fixed", "Kept with a reason", "Still open"])
    for r in data["extraction"]["rules"]:
        w.writerow([r["rule_id"], r["fixed"], r["kept"], r["open"]])
    return buf.getvalue().encode("utf-8-sig")


__all__ = ["LIGHT_EDIT", "Filters", "compute", "edit_size", "measure_all", "to_csv"]
