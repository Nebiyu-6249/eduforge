"""What the three roles are, and what each of them may do.

Granting somebody a role is IT's act: in Entra mode the roles arrive in the
token's ``roles`` claim and are never read from our database. This module only
says what each role means once it is there, so that one file answers "may this
person do that?" and every endpoint asks the same question.

A signed-in person with no role can see nothing. That is deliberate: a tenant
has thousands of accounts and only some of them teach.
"""

from __future__ import annotations

from dataclasses import dataclass

# The exact strings IT creates in the app registration. They are compared
# literally, so they must match what docs/entra-registration.md asks for.
FACULTY = "Faculty"
PROGRAM_COORDINATOR = "ProgramCoordinator"
PROJECT_TEAM = "ProjectTeam"

ALL = (FACULTY, PROGRAM_COORDINATOR, PROJECT_TEAM)


@dataclass(frozen=True)
class Role:
    value: str
    label: str
    description: str


CATALOGUE = {
    FACULTY: Role(FACULTY, "Teacher",
                  "The full tool: syllabuses, questions, quizzes and marking for their own courses."),
    PROGRAM_COORDINATOR: Role(PROGRAM_COORDINATOR, "Program coordinator",
                              "Read-only program coverage and confirmed syllabuses. Never questions, "
                              "quizzes or marks."),
    PROJECT_TEAM: Role(PROJECT_TEAM, "Project team",
                       "Everything a teacher has, plus the metrics that show whether the drafts are "
                       "good enough for a pilot."),
}


def teaches(roles: frozenset[str]) -> bool:
    """May this person open courses, questions, quizzes and marking?"""
    return bool(roles & {FACULTY, PROJECT_TEAM})


def reads_coverage(roles: frozenset[str]) -> bool:
    """May this person see program coverage and confirmed syllabuses?"""
    return bool(roles & {FACULTY, PROJECT_TEAM, PROGRAM_COORDINATOR})


def sees_metrics(roles: frozenset[str]) -> bool:
    """May this person open the project team's metrics?"""
    return PROJECT_TEAM in roles


def coordinator_only(roles: frozenset[str]) -> bool:
    """A coordinator and nothing else: the read-only accreditation view."""
    return PROGRAM_COORDINATOR in roles and not teaches(roles)


def can_offer(roles: frozenset[str]) -> dict:
    """Hints for the interface. Every endpoint checks again; hiding a button
    is never the permission."""
    return {
        "courses": teaches(roles),
        "questions": teaches(roles),
        "marking": teaches(roles),
        "reports": reads_coverage(roles),
        "metrics": sees_metrics(roles),
    }


__all__ = ["ALL", "CATALOGUE", "FACULTY", "PROGRAM_COORDINATOR", "PROJECT_TEAM", "Role",
           "can_offer", "coordinator_only", "reads_coverage", "sees_metrics", "teaches"]
