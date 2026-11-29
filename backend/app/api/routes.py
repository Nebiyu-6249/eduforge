from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs, storage, upload_scan
from app.audit import record
from app.auth import Person, current_faculty, current_person, current_team
from app.auth import roles as auth_roles
from app.config import get_settings
from app.db import get_db
from app.extraction.pipeline import UnsupportedFile
from app.extraction.schema import ExtractedSyllabus
from app.models import CourseVersion, Faculty, FieldEdit, Job, SourceFile, utcnow
from app.services import course_versions as svc
from app.services import labels
from app.validation.overview import AssessmentOverview, overview
from app.validation.rules import PLAIN_SEVERITY, PLAIN_TITLES, RULE_TITLES

from .schemas import (
    EditOut,
    EditRequest,
    FacultyOut,
    FlagOut,
    JobOut,
    PreviousVersion,
    ResolveRequest,
    RolloverRequest,
    VersionDetail,
    VersionSummary,
    job_out,
)

router = APIRouter(prefix="/api")


def _get_cv(db: Session, me: Faculty, cv_id: int) -> CourseVersion:
    cv = db.get(CourseVersion, cv_id)
    if cv is None or cv.faculty_id != me.id:  # faculty see only their own courses
        raise HTTPException(404, "Course version not found.")
    return cv


def _summary(cv: CourseVersion) -> dict:
    course = cv.record.get("course", {})
    return dict(
        id=cv.id, status=cv.status, origin=cv.origin,
        course_code=course.get("code"), course_title=course.get("title"),
        term=cv.term or cv.record.get("offering", {}).get("term"),
        version_no=cv.version_no,
        source_filename=cv.source_file.filename if cv.source_file else None,
        open_blocking=len(svc.blocking_flags(cv)),
        created_at=cv.created_at, updated_at=cv.updated_at, locked_at=cv.locked_at,
        parent_version_id=cv.parent_version_id,
    )


def _flag(f) -> FlagOut:
    return FlagOut(id=f.id, rule_id=f.rule_id, rule_title=RULE_TITLES.get(f.rule_id, f.rule_id),
                   severity=f.severity, message=f.message,
                   plain_title=PLAIN_TITLES.get(f.rule_id, RULE_TITLES.get(f.rule_id, f.rule_id)),
                   plain_message=f.plain_message or f.message,
                   plain_severity=PLAIN_SEVERITY.get(f.severity, f.severity),
                   evidence_refs=f.evidence_refs or [],
                   choices=[{"label": c["label"]} for c in (f.choices or [])],
                   status=f.status, resolution=f.resolution, resolution_note=f.resolution_note,
                   resolved_by=f.resolved_by.name if f.resolved_by else None, resolved_at=f.resolved_at)


def _detail(cv: CourseVersion) -> VersionDetail:
    from sqlalchemy.orm import object_session

    from app.models import Export

    order = {"open": 0, "resolved": 1, "cleared": 2}
    sev = {"error": 0, "warning": 1, "info": 2}
    flags = sorted(cv.flags, key=lambda f: (order.get(f.status, 9), sev.get(f.severity, 9), f.id))
    prev = svc.previous_version(cv) if cv.status in svc.EDITABLE else None
    db = object_session(cv)
    exports = db.scalar(select(func.count(Export.id)).where(Export.course_version_id == cv.id)) if db else 0
    return VersionDetail(
        **_summary(cv), record=cv.record, flags=[_flag(f) for f in flags], edit_count=len(cv.edits),
        export_count=exports or 0,
        can_lock=cv.status in svc.EDITABLE and not svc.blocking_flags(cv),
        previous=PreviousVersion(id=prev.id, term=prev.term, version_no=prev.version_no,
                                 matching_settled_flags=len(svc.carry_over_matches(cv, prev))) if prev else None,
    )


def _run(db: Session, fn, *args):
    try:
        out = fn(db, *args)
        db.commit()
        return out
    except svc.WorkflowError as e:
        db.rollback()
        raise HTTPException(e.status, {"message": str(e), "items": e.detail} if e.detail else str(e)) from e


# --------------------------------------------------------------------------- #

@router.get("/health")
def health():
    return {"ok": True}


@router.get("/me", response_model=FacultyOut)
def me(person: Person = Depends(current_person)):
    """Who is acting. Roles come from the token, or from the seeded demo
    account; never from a list of addresses in the configuration."""
    who = person.faculty
    return FacultyOut(id=who.id, email=who.email, name=who.name,
                      is_team=auth_roles.sees_metrics(person.roles))


@router.get("/rules")
def rules():
    return RULE_TITLES


@router.post("/syllabi", response_model=JobOut, status_code=202)
async def upload_syllabus(file: UploadFile = File(...), anyway: bool = False, db: Session = Depends(get_db),
                          me: Faculty = Depends(current_faculty)):
    """Store the file now; extraction + validation run as a job (plan 1.9).
    Poll GET /api/jobs/{id}; its result holds the new course_version_id.

    On the public demo, a file that names a university address is held back
    once with a warning. ``anyway=1`` goes ahead: the person may have a reason,
    and a tool that only says no gets worked around.
    """
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {get_settings().max_upload_mb} MB.")
    if not data:
        raise HTTPException(422, "Empty file.")
    if get_settings().auth_mode == "demo" and not anyway:
        found = upload_scan.university_addresses(file.filename or "", data)
        if found:
            raise HTTPException(409, {"message": upload_scan.WARNING, "can_override": True,
                                      "addresses": found[:3]})
    try:
        sf = svc.store_file(db, me, file.filename or "syllabus", data)
    except UnsupportedFile as e:
        db.rollback()
        raise HTTPException(415, str(e)) from e
    record(db, me, "syllabus_upload", {"source_file_id": sf.id, "filename": sf.filename, "sha256": sf.sha256})
    db.commit()
    job = jobs.enqueue(db, "extract", me, {"source_file_id": sf.id, "filename": sf.filename},
                       title=f"Reading {sf.filename}", size=len(data))
    return job_out(job)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    job = db.get(Job, job_id)
    if job is None or job.faculty_id != me.id:
        raise HTTPException(404, "Job not found.")
    return job_out(job, _course_label(db, job.course_version_id))


def _course_label(db: Session, cv_id: int | None) -> str | None:
    if cv_id is None:
        return None
    cv = db.get(CourseVersion, cv_id)
    if cv is None:
        return None
    rec = cv.record or {}
    code = (rec.get("course") or {}).get("code")
    if not code and cv.course is not None:
        code = cv.course.code
    return code or None


@router.get("/limits")
def limits(me: Faculty = Depends(current_faculty)):
    """What the upload pages tell teachers before they choose files."""
    return {"max_upload_mb": get_settings().max_upload_mb,
            "material_types": ["pdf", "pptx", "docx", "txt", "md"], "syllabus_types": ["pdf", "docx"]}


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(active: int = 0, recent: int = 0, db: Session = Depends(get_db),
              me: Faculty = Depends(current_faculty)):
    """What this teacher has running, and what finished in the last day.

    The activity panel polls this, so a teacher who walked away can see where
    their work got to and click back into it.
    """
    jobs.sweep_stale(db)
    q = select(Job).where(Job.faculty_id == me.id)
    if active:
        q = q.where(Job.status.in_(("queued", "running"))).order_by(Job.id)
    elif recent:
        day_ago = utcnow() - timedelta(hours=24)
        q = q.where(Job.status.in_(("done", "failed")), Job.finished_at >= day_ago)
        q = q.order_by(Job.finished_at.desc())
    else:
        q = q.order_by(Job.id.desc()).limit(50)
    rows = list(db.scalars(q))
    labels_by_cv = {cv_id: _course_label(db, cv_id) for cv_id in {j.course_version_id for j in rows}}
    return [job_out(j, labels_by_cv.get(j.course_version_id)) for j in rows]


@router.get("/course-versions", response_model=list[VersionSummary])
def list_versions(term: str | None = None, include_superseded: bool = False, db: Session = Depends(get_db),
                  me: Faculty = Depends(current_faculty)):
    q = select(CourseVersion).where(CourseVersion.faculty_id == me.id).order_by(CourseVersion.updated_at.desc())
    rows = db.scalars(q).all()
    out = [VersionSummary(**_summary(cv)) for cv in rows if include_superseded or cv.status != "superseded"]
    if term:
        out = [v for v in out if (v.term or "").lower() == term.lower()]
    return out


@router.get("/course-versions/{cv_id}", response_model=VersionDetail)
def get_version(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    return _detail(_get_cv(db, me, cv_id))


@router.patch("/course-versions/{cv_id}/record", response_model=VersionDetail)
def edit_record(cv_id: int, body: EditRequest, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    _run(db, svc.apply_edits, cv, me, [o.model_dump() for o in body.ops], body.note)
    db.refresh(cv)
    return _detail(cv)


@router.post("/course-versions/{cv_id}/flags/{flag_id}/resolve", response_model=VersionDetail)
def resolve(cv_id: int, flag_id: int, body: ResolveRequest, db: Session = Depends(get_db),
            me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    _run(db, svc.resolve_flag, cv, me, flag_id, body.action, body.note)
    db.refresh(cv)
    return _detail(cv)


@router.post("/course-versions/{cv_id}/revalidate", response_model=VersionDetail)
def revalidate(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    if cv.status not in svc.EDITABLE:
        raise HTTPException(409, f"This version is {cv.status}.")
    _run(db, svc.revalidate, cv, me, True)
    db.refresh(cv)
    return _detail(cv)


@router.post("/course-versions/{cv_id}/lock", response_model=VersionDetail)
def lock(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    record(db, me, "lock", {"course_version_id": cv.id})
    _run(db, svc.lock, cv, me)
    db.refresh(cv)
    return _detail(cv)


@router.post("/course-versions/{cv_id}/revise", response_model=VersionDetail, status_code=201)
def revise(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    new = _run(db, svc.revise, _get_cv(db, me, cv_id), me)
    db.refresh(new)
    return _detail(new)


@router.post("/course-versions/{cv_id}/rollover", response_model=VersionDetail, status_code=201)
def rollover(cv_id: int, body: RolloverRequest, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    new = _run(db, svc.rollover, _get_cv(db, me, cv_id), me, body.term)
    db.refresh(new)
    return _detail(new)


@router.delete("/course-versions/{cv_id}", status_code=204)
def discard(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    """Delete a course from "My courses": the syllabus and everything made from
    it (see app/services/delete_course.py for what goes and when it refuses)."""
    from app.services.delete_course import delete_course

    _run(db, delete_course, _get_cv(db, me, cv_id), me)


GROUP_GAP_SECONDS = 3.0  # edits this close together, by the same person, were one save


def _grouped(cv: CourseVersion) -> list[tuple[int, FieldEdit]]:
    """(group number, edit) for every edit, oldest first. One save of several
    ops (an assessment fixed in the dialog) becomes one group."""
    out: list[tuple[int, FieldEdit]] = []
    group = 0
    prev = None
    for e in sorted(cv.edits, key=lambda x: (x.at, x.id)):
        if prev is None or e.edited_by_id != prev.edited_by_id or (e.at - prev.at).total_seconds() > GROUP_GAP_SECONDS:
            group += 1
        out.append((group, e))
        prev = e
    return out


@router.get("/course-versions/{cv_id}/edits", response_model=list[EditOut])
def edits(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    rec = cv.record
    out = []
    for group, e in _grouped(cv):
        op_label, label, old_text, new_text = labels.describe(rec, e.op, e.field_path, e.old_value, e.new_value)
        out.append(EditOut(id=e.id, op=e.op, field_path=e.field_path, old_value=e.old_value, new_value=e.new_value,
                           note=e.note, edited_by=e.edited_by.name, at=e.at, op_label=op_label, label=label,
                           old_text=old_text, new_text=new_text, group=group))
    return out


@router.get("/course-versions/{cv_id}/assessment-overview", response_model=AssessmentOverview)
def assessment_overview(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    """One row per assessment across the weight table, the matrix and the
    schedule, with the open flags that touch each row."""
    cv = _get_cv(db, me, cv_id)
    return overview(ExtractedSyllabus.model_validate(cv.record), list(cv.flags))


@router.get("/course-versions/{cv_id}/coverage")
def coverage(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    return svc.coverage(_get_cv(db, me, cv_id))


def _safe_name(name: str) -> str:
    """A file name safe inside a Content-Disposition header."""
    import re

    return re.sub(r"[^\w.\- ]+", "_", name)[:150] or "file"


@router.get("/course-versions/{cv_id}/source")
def source_file(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    sf: SourceFile | None = cv.source_file
    if sf is None:
        raise HTTPException(404, "No source file.")
    data = storage.get(db, sf.storage_key)
    if data is None:
        raise HTTPException(410, "The stored file is missing.")
    record(db, me, "source_download", {"course_version_id": cv.id, "source_file_id": sf.id})
    db.commit()
    return Response(data, media_type=sf.mime,
                    headers={"Content-Disposition": f'attachment; filename="{_safe_name(sf.filename)}"'})


@router.get("/course-versions/{cv_id}/source/pages/{page}")
def source_page(cv_id: int, page: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    """PNG of one page of the uploaded PDF, for the review screen's source panel
    (plan 1.11). Rendered once, then cached next to the stored file."""
    cv = _get_cv(db, me, cv_id)
    sf: SourceFile | None = cv.source_file
    if sf is None or not sf.mime.endswith("pdf"):
        raise HTTPException(404, "Page images exist only for PDF syllabi.")
    cache = storage.cache_dir() / "pages" / sf.sha256 / f"{page}.png"
    if not cache.exists():
        import io

        import pdfplumber

        src = storage.get(db, sf.storage_key)
        if src is None:
            raise HTTPException(410, "The stored file is missing.")
        with pdfplumber.open(io.BytesIO(src)) as pdf:
            if not 1 <= page <= len(pdf.pages):
                raise HTTPException(404, f"The file has {len(pdf.pages)} pages.")
            cache.parent.mkdir(parents=True, exist_ok=True)
            pdf.pages[page - 1].to_image(resolution=110).original.save(cache, format="PNG")
    return FileResponse(cache, media_type="image/png")


class ChooseRequest(BaseModel):
    choice: int


@router.post("/course-versions/{cv_id}/flags/{flag_id}/choose", response_model=VersionDetail)
def choose(cv_id: int, flag_id: int, body: ChooseRequest, db: Session = Depends(get_db),
           me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    _run(db, svc.choose_value, cv, me, flag_id, body.choice)
    db.refresh(cv)
    return _detail(cv)


@router.get("/course-versions/{cv_id}/edits.csv")
def edits_csv(cv_id: int, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    """Edit log export (plan 1.12): every change against the uploaded file."""
    import csv
    import io
    import json

    cv = _get_cv(db, me, cv_id)
    rec = cv.record
    buf = io.StringIO()
    w = csv.writer(buf)
    # Readable columns first, then the raw path and JSON values for the audit.
    w.writerow(["when_utc", "who", "save", "change", "field", "before", "after", "note",
                "raw_op", "raw_path", "raw_old_value", "raw_new_value"])
    for group, e in _grouped(cv):
        op_label, label, old_text, new_text = labels.describe(rec, e.op, e.field_path, e.old_value, e.new_value)
        w.writerow([e.at.isoformat(), e.edited_by.name, group, op_label, label, old_text, new_text, e.note or "",
                    e.op, e.field_path,
                    json.dumps(e.old_value, ensure_ascii=False), json.dumps(e.new_value, ensure_ascii=False)])
    code = (cv.record.get("course", {}).get("code") or "course").replace(" ", "")
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{code}_v{cv.id}_edit_log.csv"'})


class CarryOverRequest(BaseModel):
    from_version_id: int


@router.post("/course-versions/{cv_id}/carry-over", response_model=VersionDetail)
def carry_over(cv_id: int, body: CarryOverRequest, db: Session = Depends(get_db),
               me: Faculty = Depends(current_faculty)):
    cv = _get_cv(db, me, cv_id)
    _run(db, svc.carry_over, cv, me, body.from_version_id)
    db.refresh(cv)
    return _detail(cv)


def _filters(course: str | None, item_type: str | None, prompt_version: str | None,
             since: str | None, until: str | None, include_demo: bool):
    from app.metrics import Filters

    def when(v: str | None, end: bool) -> datetime | None:
        if not v:
            return None
        try:
            d = datetime.fromisoformat(v)
        except ValueError as e:
            raise HTTPException(422, f"'{v}' is not a date. Use YYYY-MM-DD.") from e
        return d.replace(hour=23, minute=59, second=59) if end and len(v) == 10 else d

    return Filters(course=course or None, item_type=item_type or None, prompt_version=prompt_version or None,
                   since=when(since, False), until=when(until, True), include_demo=include_demo)


@router.get("/team/metrics")
def team_metrics(course: str | None = None, item_type: str | None = None, prompt_version: str | None = None,
                 since: str | None = None, until: str | None = None, include_demo: bool = False,
                 db: Session = Depends(get_db), me: Faculty = Depends(current_team)):
    """Plan 2.11: approval rate, edit size, the automatic checks, what the
    syllabus checker found, AI usage and marking agreement, per type, course
    and prompt version. The project team's role, from the token; there is
    no list of addresses any more."""
    from app import metrics

    return metrics.compute(db, _filters(course, item_type, prompt_version, since, until, include_demo))


@router.get("/team/metrics.csv")
def team_metrics_csv(course: str | None = None, item_type: str | None = None, prompt_version: str | None = None,
                     since: str | None = None, until: str | None = None, include_demo: bool = False,
                     db: Session = Depends(get_db), me: Faculty = Depends(current_team)):
    """The filtered view as one file, so it can go in a report."""
    from app import metrics

    data = metrics.compute(db, _filters(course, item_type, prompt_version, since, until, include_demo))
    return Response(content=metrics.to_csv(data), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="eduforge_team_metrics.csv"'})


@router.get("/team/items")
def team_items(ids: str = "", db: Session = Depends(get_db), me: Faculty = Depends(current_team)):
    """The items behind a number on the metrics page, so it can be opened."""
    from app.drafts.schemas import TYPE_LABELS
    from app.models import Item

    wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    if not wanted:
        return []
    rows = db.scalars(select(Item).where(Item.id.in_(wanted)).order_by(Item.id)).all()
    out = []
    for it in rows:
        body = it.body_json or {}
        out.append({
            "id": it.id, "course_version_id": it.course_version_id, "type": it.type,
            "type_label": TYPE_LABELS.get(it.type, it.type), "status": it.status,
            "prompt_version": it.prompt_version,
            "summary": str(body.get("stem") or body.get("question") or body.get("statement")
                           or body.get("title") or "")[:160],
        })
    return out


@router.get("/audit")
def my_audit(limit: int = 200, db: Session = Depends(get_db), me: Faculty = Depends(current_faculty)):
    """Your own security-relevant actions (sign-ins, uploads, locks, exports, downloads)."""
    from app.models import AuditEvent

    rows = db.scalars(select(AuditEvent).where(AuditEvent.faculty_id == me.id)
                      .order_by(AuditEvent.id.desc()).limit(min(limit, 1000))).all()
    return [{"action": a.action, "detail": a.detail, "at": a.at} for a in rows]
