"""Build one plan session's card and payload.

The one place a session's length becomes its stored payload: the card on its
set, sized to the minutes, with its load, notes, intent and the thresholds it
is built on. :mod:`endury.planning.materialize_plan` builds a new plan's
sessions here, :mod:`endury.planning.adjust_week` rebuilds a stored one, and
a swap and an extra session build theirs, so a session restored from what it
stores is the session the plan held.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from endury.intervals.workout_dsl import stored_thresholds
from endury.planner.activity.materialize import (
    activity_brief,
    activity_display_name,
    assignment_target_tss,
)
from endury.planner.activity.sets import with_set
from endury.planner.activity.shapes.base import ActivityDefinition
from endury.planner.activity.steps import session_coaching_notes
from endury.planner.foundations.types import GoalType
from endury.planning.wire.sessions import serialize_planned_session
from endury.planning.wire.types import SerializedSessionPayload
from endury.training.load import ResolverProtocol

#: The title prefix of an optional session (R-SESS-037).
OPTIONAL_TITLE_PREFIX = "Optional: "


def build_session_payload(
    activity: ActivityDefinition,
    minutes: float,
    resolver: ResolverProtocol | None,
    goal: GoalType,
    *,
    slot_id: str,
    session_date: date,
    week_index: int,
    phase_type: str,
    is_recovery_week: bool,
    duration_target_minutes: float | None,
    set_index: int = 0,
    why_details: Sequence[str] = (),
    optional: bool = False,
    request_note: str | None = None,
    trim_note: str | None = None,
) -> SerializedSessionPayload:
    """Build a session's card at a length and serialize it.

    Args:
        activity: The session's registry card.
        minutes: The length to build the card to.
        resolver: Athlete threshold resolver (``None`` → registry defaults).
        goal: The plan's goal type, for goal-gated coaching notes.
        slot_id: Stable session slot identifier.
        session_date: The session's day.
        week_index: 0-indexed plan week.
        phase_type: Phase value string of that week.
        is_recovery_week: Whether that week is a recovery week.
        duration_target_minutes: The length a later adjustment scales from:
            ``minutes`` itself, unless this card is a trimmed one or an extra
            session, whose base is the length its card came out at. Stored
            unrounded, because a tenth of a minute off builds another card.
        set_index: The set of ``activity`` to build on; 0 for its own.
        why_details: Athlete-facing "why this session" paragraphs.
        optional: The session is outside the plan's load, and its title says
            so on the card and on the intervals.icu calendar (R-SESS-037).
        request_note: The sentence that says the session is there on the
            athlete's request. It follows the brief in the intent and is
            stored, so a rebuild can put it back.
        trim_note: The sentence that says this card is a shortened one.

    Returns:
        The session payload.
    """
    card = with_set(activity, set_index)
    target_tss = assignment_target_tss(card, minutes / 60.0, resolver)
    workout = card.build(target_tss, resolver=resolver)
    duration_min = card.duration_minutes_exact(target_tss, resolver=resolver)
    intent = [activity_brief(card.key, card.family), request_note, trim_note]
    return serialize_planned_session(
        slot_id=slot_id,
        session_date=session_date,
        week_index=week_index,
        phase_type=phase_type,
        sport=card.sport.value,
        activity_key=card.key.value,
        family=card.family.value,
        is_recovery_week=is_recovery_week,
        coaching_intent=" ".join(sentence for sentence in intent if sentence),
        hardness=card.hardness,
        workout=workout,
        workout_name=(OPTIONAL_TITLE_PREFIX if optional else "")
        + activity_display_name(card.key),
        target_tss=target_tss,
        achieved_tss=card.achieved_tss(target_tss, resolver=resolver),
        duration_minutes=duration_min,
        duration_target_minutes=duration_target_minutes,
        tid_fractions=card.tid_fractions(target_tss, resolver=resolver),
        coaching_notes=session_coaching_notes(
            card, workout, duration_min=duration_min, resolver=resolver, goal=goal
        ),
        why_details=why_details,
        optional=optional,
        set_index=set_index,
        built_on=stored_thresholds(card.sport, resolver),
        request_note=request_note,
    )
