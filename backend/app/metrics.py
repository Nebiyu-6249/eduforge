"""Built-in metrics for the team (plan 2.11; gate 2 in 14.3).

Per item type, course and prompt version:

* approval rate      = approved / (approved + rejected)
* edit size          = 1 - difflib ratio between the model's draft text and
                       the approved text (0 = untouched, 1 = rewritten)
* light-edit rate    = approved items with edit size <= LIGHT_EDIT (gate 2:
                       >= 70% of pilot drafts approved with light edits)
* rejection reasons  = notes on reject / regenerate events
* time to review     = median hours from draft to its first approve/reject

The dashboard is for the team, not faculty (TEAM_EMAILS).

Speed matters here: this page used to take about nine seconds on the live data
because every item was measured once per grouping, and its revisions and events
were fetched one query at a time. Each item is now measured exactly once, from
rows loaded in three queries, and the groupings only add numbers up.
"""

from __future__ import annotations

import difflib
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .drafts.quality import Draft, item_text
from .models import Course, CourseVersion, Item

LIGHT_EDIT = 0.2  # the team must fix this before the pilot starts (plan 14.3 gate 2)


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
    prompt_version: str
    status: str
    edit_size: float | None
    hours_to_review: float | None
    reasons: list[str] = field(default_factory=list)


def _measure(item: Item, course_code: str) -> Measured:
    first: datetime | None = None
    reasons: list[str] = []
    for e in item.events:
        if first is None and e.action in {"approve", "reject", "regenerate"}:
            first = e.at
        if e.action in {"reject", "regenerate"} and e.notes:
            reasons.append(e.notes)
    return Measured(
        item_id=item.id,
        type=item.type,
        course=course_code,
        prompt_version=item.prompt_version,
        status=item.status,
        edit_size=edit_size(item) if item.status == "approved" else None,
        hours_to_review=(first - item.created_at).total_seconds() / 3600 if first else None,
        reasons=reasons,
    )


def _summarise(rows: list[Measured]) -> dict:
    approved = [r for r in rows if r.status == "approved"]
    rejected = [r for r in rows if r.status == "rejected"]
    decided = len(approved) + len(rejected)
    sizes = [r.edit_size for r in approved if r.edit_size is not None]
    hours = [r.hours_to_review for r in rows if r.hours_to_review is not None]
    reasons = [n for r in rows for n in r.reasons]
    return {
        "drafts": len(rows),
        "approved": len(approved),
        "rejected": len(rejected),
        "pending": len(rows) - decided,
        "approval_rate": round(len(approved) / decided, 3) if decided else None,
        "median_edit_size": round(statistics.median(sizes), 3) if sizes else None,
        # The denominator is every approved item we could measure, so an
        # untouched one counts in its favour and an unmeasurable one is left out
        # rather than counted against it.
        "light_edit_rate": round(sum(1 for s in sizes if s <= LIGHT_EDIT) / len(sizes), 3) if sizes else None,
        "measured": len(sizes),
        "median_hours_to_review": round(statistics.median(hours), 2) if hours else None,
        "rejection_reasons": reasons[-20:],
    }


def measure_all(db: Session) -> list[Measured]:
    """Every item, measured once, from rows loaded in bulk."""
    rows = db.execute(
        select(Item, Course.code)
        .join(CourseVersion, Item.course_version_id == CourseVersion.id)
        .join(Course, CourseVersion.course_id == Course.id)
        .options(selectinload(Item.revisions), selectinload(Item.events))
    ).all()
    return [_measure(item, code) for item, code in rows]


def compute(db: Session) -> dict:
    measured = measure_all(db)

    groups: dict[tuple[str, str, str], list[Measured]] = defaultdict(list)
    by_type_rows: dict[str, list[Measured]] = defaultdict(list)
    for r in measured:
        groups[(r.type, r.course, r.prompt_version)].append(r)
        by_type_rows[r.type].append(r)

    by_group = [{"type": t, "course": c, "prompt_version": pv, **_summarise(rows)}
                for (t, c, pv), rows in sorted(groups.items())]
    by_type = {t: _summarise(rows) for t, rows in sorted(by_type_rows.items())}
    overall = _summarise(measured)
    return {
        "light_edit_threshold": LIGHT_EDIT,
        "overall": overall,
        "gate2_light_edit_rate": overall["light_edit_rate"],
        "by_type": by_type,
        "by_group": by_group,
    }
