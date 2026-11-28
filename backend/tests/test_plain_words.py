"""Words a teacher reads, and papers they can tell apart.

A check written for whoever is debugging the model ("1/5 - claims analyze,
reads as Remember.") is not a sentence a teacher can act on; two papers both
called "Quiz 1 Version A" cannot be told apart anywhere they are listed; and
"this one has been replaced" sends somebody looking for a version that does not
exist when all they have to do is confirm the one in front of them.
"""

from __future__ import annotations

import pytest

from app.builder import quiz
from app.drafts.quality import plain_detail
from app.grading.service import own_cv
from app.models import CourseVersion, Faculty
from app.services.course_versions import WorkflowError
from tests.synth.specs import STAT100
from tests.test_drafts import locked


def test_a_check_is_offered_in_plain_words_with_the_raw_text_kept():
    raw = "1/5 - claims analyze, reads as Remember. The item recalls a memorised sequence."
    plain = plain_detail("bloom_fit", "warn", raw)
    assert plain.startswith("Check the level: the question reads as Remember, but its outcome asks for Analyze.")
    assert "1/5" not in plain and "/5" not in plain

    assert plain_detail("clo_alignment", "fail", "1/5 - The item tests Python basics.").startswith(
        "Check the outcome: ")
    # Nothing to act on when the check passed or did not run.
    assert plain_detail("bloom_fit", "pass", "5/5 - fine") == ""
    assert plain_detail("answer_key", "skipped", "No model configured.") == ""


def test_marking_tells_an_unconfirmed_syllabus_from_a_replaced_one(env):

    from app.models import CourseVersion, Faculty

    client, Session = env
    v = __import__("tests.test_api_workflow", fromlist=["upload"]).upload(client, STAT100, "pdf")
    with Session() as db:
        cv = db.get(CourseVersion, v["id"])
        me = db.get(Faculty, cv.faculty_id)

        with pytest.raises(WorkflowError) as e:
            own_cv(db, me, cv.id)
        assert "Confirm this syllabus first" in str(e.value)
        assert "replaced" not in str(e.value)

        cv.status = "superseded"
        db.flush()
        with pytest.raises(WorkflowError) as e:
            own_cv(db, me, cv.id)
        assert "replaced by a newer version" in str(e.value)


def test_a_second_paper_for_one_assessment_gets_the_next_letter(env):
    """Two quizzes both called "Quiz #1 Version A" are confusing on the quiz
    list, in Marking and on the Blackboard page."""
    client, Session = env
    cv = locked(client, STAT100)
    with Session() as db:
        cvr = db.get(CourseVersion, cv)
        me = db.get(Faculty, cvr.faculty_id)
        mix = quiz.parse_mix([{"type": "mcq", "count": 1}])
        first = quiz.start(db, cvr, me, assessment_name="Quiz 1", mix=mix, clo_numbers=[1], weeks=[1],
                           difficulty="medium")
        db.commit()
        second = quiz.start(db, cvr, me, assessment_name="Quiz 1", mix=mix, clo_numbers=[1], weeks=[1],
                            difficulty="medium")
        db.commit()
        assert [first.version_label, second.version_label] == ["A", "B"]
        # The builder's own way of making papers agrees.
        assert quiz.free_labels(db, cvr.id, "Quiz 1", 2) == ["C", "D"]
        assert quiz.free_labels(db, cvr.id, "Midterm", 2) == ["A", "B"]
