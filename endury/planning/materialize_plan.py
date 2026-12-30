"""Materialize a planner ``PlanResult`` into API session payloads.

Bridges the planner's hours-space output (``PlacedSession`` +
``ActivityAssignment``) to the frontend/persistence session shape
(``SerializedSessionPayload``): each assignment names its card, set and
minutes, and :mod:`endury.planning.session_card` builds the payload.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta

from endury.common import clock
from endury.planner.activity import ensure_registry_loaded, get_activity
from endury.planner.activity.sets import set_index, set_occurrences
from endury.planner.foundations.types import ActivityKey, PlacedSession, WeekMode
from endury.planner.pipeline import PlanResult
from endury.planner.sessions.why import compose_why_details
from endury.planning.session_card import build_session_payload
from endury.planning.wire.types import SerializedSessionPayload
from endury.training.load import ResolverProtocol


def drop_past(
    sessions: list[SerializedSessionPayload],
    training_start: date,
    today: date | None = None,
) -> list[SerializedSessionPayload]:
    """Drop the days of a plan's opening week that are already behind us.

    A plan generated today starts on *this* week's Monday so the athlete
    begins immediately, but week 0 can then open on days already elapsed;
    trimming here keeps the preview, the persisted rows, and the pushed
    intervals.icu events in agreement. Only a plan starting in the current
    week is trimmed — a start further back is a deliberate historical plan
    (replan replays, reports) and is returned whole.

    Args:
        sessions: Materialized sessions, ordered by date.
        training_start: The plan's first Monday.
        today: Reference date (defaults to the app clock).

    Returns:
        The sessions dated today onwards, in input order.
    """
    today = today or clock.today()
    if training_start != today - timedelta(days=today.weekday()):
        return sessions
    cutoff = today.isoformat()
    return [session for session in sessions if session["date"] >= cutoff]


def materialize_sessions(
    result: PlanResult,
    resolver: ResolverProtocol | None,
    before: Mapping[ActivityKey, int] | None = None,
    first_day: date = date.min,
) -> list[SerializedSessionPayload]:
    """Materialize every assigned session of a plan into API payloads.

    Args:
        result: Pipeline output (phase plan, sized sessions, assignments).
        resolver: Athlete threshold resolver (``None`` → registry defaults).
        before: How many sessions of each type the weeks behind a replan
            held, so a recurring type goes on with its next set.
        first_day: The day a mid-week replan resumes on (see
            ``compose_why_details``).

    Returns:
        Serialized sessions ordered by date then slot_id.
    """
    ensure_registry_loaded()
    by_slot: dict[str, PlacedSession] = {s.slot_id: s for s in result.sessions}
    weeks = result.phase_plan.weeks
    goal = result.phase_plan.a_goal.goal_type
    ordered = sorted(result.assignments, key=lambda a: (a.date.isoformat(), a.slot_id))

    # A session type that recurs rotates through its sets.
    occurrences = set_occurrences(ordered, before)
    why_details = compose_why_details(result, first_day)

    payloads: list[SerializedSessionPayload] = []
    for assignment in ordered:
        placed = by_slot[assignment.slot_id]
        week_spec = weeks[placed.week]
        minutes = assignment.target_hours * 60.0
        payloads.append(
            build_session_payload(
                get_activity(assignment.activity_key),
                minutes,
                resolver,
                goal,
                slot_id=assignment.slot_id,
                session_date=assignment.date,
                week_index=placed.week,
                phase_type=week_spec.phase.value,
                is_recovery_week=week_spec.mode is WeekMode.RECOVERY,
                duration_target_minutes=minutes,
                set_index=set_index(
                    assignment.activity_key, occurrences[assignment.slot_id]
                ),
                why_details=why_details.get(assignment.slot_id, []),
                optional=placed.optional_reason is not None,
            )
        )
    return payloads
