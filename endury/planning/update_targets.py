"""Put a plan's coming sessions on the athlete's current thresholds.

A card holds the watts, paces and metres of the thresholds it was built on.
When the athlete saves a new threshold the watch follows at once, because a
workout goes out as percentages, but the card keeps its numbers until its
session is rebuilt. This verb rebuilds every coming session whose recorded
thresholds (``built_on``, else the ones the plan was made on) differ from
the live ones: same length, same set, same trim, new targets.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from typing import Any, NamedTuple

from endury.common import clock
from endury.intervals.workout_dsl import stored_thresholds
from endury.planner.activity.shapes.base import ActivityDefinition
from endury.planner.foundations.types import GoalType, SportType
from endury.planning.adjust_week import (
    TRIM_NOTE,
    StoredWindow,
    WeekAdjustment,
    _apply,
    _change,
    _edited_caveat,
    _own_set,
    _rebuild,
    _rewritable,
    load_window,
)
from endury.planning.commit_plan import load_plan_context_summary, read_athlete_state
from endury.planning.generate_plan import SOLVER_VERSION
from endury.planning.load_planner_metrics import PlannerRepos
from endury.training.load import LoadMetricContext

#: The trim sentence a shortened session carries, read back for its percent.
_TRIM = re.compile(
    " "
    + re.escape(TRIM_NOTE)
    .replace(r"\{percent\}", r"(\d+)")
    .replace(r"\{reason\}", "(.+)")
    + "$"
)


class _Stale(NamedTuple):
    """One coming session built on thresholds that have since moved.

    Attributes:
        row: Its ``plan_sessions`` row.
        entry: Its solve entry.
        activity: Its registry card.
        recorded: The thresholds it is built on.
        live: The athlete's thresholds for its sport now.
        as_built: The live resolver with that sport set back to ``recorded``.
    """

    row: Any
    entry: dict[str, Any]
    activity: ActivityDefinition
    recorded: Mapping[str, Any]
    live: Mapping[str, Any]
    as_built: LoadMetricContext


def _clock(seconds: float) -> str:
    """Format seconds as ``M:SS``."""
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _whole(value: float) -> str:
    return str(round(value))


#: Each threshold a card is built on: its name for the athlete, how its
#: value reads, and its unit; in the order the moves are listed.
_THRESHOLDS: tuple[tuple[SportType, str, str, Callable[[float], str], str], ...] = (
    (
        SportType.RUNNING,
        "threshold_pace_sec_per_km",
        "Run threshold pace",
        _clock,
        "/km",
    ),
    (SportType.RUNNING, "lthr_bpm", "Run threshold heart rate", _whole, "bpm"),
    (SportType.CYCLING, "ftp_watts", "Ride FTP", _whole, "W"),
    (SportType.CYCLING, "lthr_bpm", "Ride threshold heart rate", _whole, "bpm"),
    (SportType.SWIMMING, "css_sec_per_100m", "Swim CSS", _clock, "/100 m"),
)


def _as_built(
    resolver: LoadMetricContext, sport: SportType, recorded: Mapping[str, Any]
) -> LoadMetricContext:
    """Return the live thresholds with one sport's set back to the recorded.

    A session stored without its set is found by its card's layout, and a
    swim's layout is its metres: they fit a set only at the CSS they were
    built on.
    """
    if sport is SportType.RUNNING:
        pace = recorded.get("threshold_pace_sec_per_km")
        return replace(
            resolver,
            running_threshold_pace_min_per_km=pace / 60.0 if pace else None,
            running_lthr_bpm=recorded.get("lthr_bpm"),
        )
    if sport is SportType.CYCLING:
        return replace(
            resolver,
            cycling_ftp_watts=recorded.get("ftp_watts"),
            cycling_lthr_bpm=recorded.get("lthr_bpm"),
        )
    return replace(resolver, swim_css_sec_per_100m=recorded.get("css_sec_per_100m"))


def _present_trim(entry: Mapping[str, Any]) -> tuple[float, str]:
    """Return the trim a stored session carries as ``(factor, reason)``."""
    found = _TRIM.search(str(entry.get("coaching_intent") or ""))
    return (int(found[1]) / 100.0, found[2]) if found else (1.0, "")


def _stale(
    repos: PlannerRepos, today: date
) -> tuple[StoredWindow | None, list[_Stale]]:
    """Find the coming sessions built on thresholds that have since moved.

    A session whose sport has lost a threshold it was built on is left out:
    rebuilt, its card would lose the targets that threshold gave it.

    Returns:
        ``(window, stale sessions)``; no window without an active plan or
        without live thresholds.
    """
    active = repos.plan.get_active()
    if active is None:
        return None, []
    try:
        window = load_window(repos, today, date.fromisoformat(str(active.goal_date)))
    except ValueError:
        return None, []
    resolver = window.resolver
    if resolver is None:
        return None, []
    made_on = read_athlete_state(active).get("thresholds") or {}
    stale: list[_Stale] = []
    open_rows, _ = _rewritable(window.rows, window.entries, window.race_dates)
    for row, entry, activity in open_rows:
        sport = SportType(str(row.sport))
        live = stored_thresholds(sport, resolver)
        recorded = entry.get("built_on") or {
            name: value
            for name, value in (made_on.get(sport.value) or {}).items()
            if value
        }
        if live != recorded and set(recorded) <= set(live):
            built = _as_built(resolver, sport, recorded)
            stale.append(_Stale(row, entry, activity, recorded, live, built))
    return window, stale


def _moves(stale: list[_Stale]) -> list[str]:
    """Say which thresholds moved, one line each, for the athlete."""
    lines = []
    for sport, field, label, show, unit in _THRESHOLDS:
        pairs = {
            (session.recorded.get(field), session.live[field])
            for session in stale
            if str(session.row.sport) == sport.value
            and field in session.live
            and session.recorded.get(field) != session.live[field]
        }
        for before, after in sorted(pairs, key=lambda pair: pair[0] or 0.0):
            was = f"{show(before)} → " if before else "now "
            lines.append(f"{label} {was}{show(after)} {unit}")
    return lines


def targets_status(repos: PlannerRepos, today: date | None = None) -> dict[str, Any]:
    """Report whether the plan's coming cards lag the athlete's thresholds.

    Builds no card, so the plan header can ask on every load.

    Args:
        repos: Repository container.
        today: Reference date (defaults to the app clock).

    Returns:
        ``{"stale": sessions an update would rewrite, "moves": one line per
        threshold that moved}``.
    """
    _, stale = _stale(repos, today or clock.today())
    return {"stale": len(stale), "moves": _moves(stale)}


def update_targets(
    *,
    repos: PlannerRepos,
    client: Any | None,
    confirm: bool,
    today: date | None = None,
    maybe_get_coach: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Preview or apply the rebuild of every coming session on new thresholds.

    Each session is rebuilt as a restore rebuilds it: from its booked
    minutes, on its own set, with its request sentence, and at the trim it
    carries. Only its targets follow the new thresholds (and a swim's metres,
    which are its minutes at the athlete's CSS).

    Args:
        repos: Repository container.
        client: intervals.icu client, or ``None`` when unconfigured.
        confirm: Must be True to write anything.
        today: Reference date (defaults to the app clock).
        maybe_get_coach: Coach accessor for the plan-context refresh.

    Returns:
        ``status`` (``empty``, ``preview`` or ``ok``), ``updated`` (the
        sessions rewritten), ``moves``, ``edited`` (the sentence naming
        sessions the athlete rewrote on intervals.icu, or None) and ``push``.
    """
    today = today or clock.today()
    window, stale = _stale(repos, today)
    result: dict[str, Any] = {
        "status": "empty",
        "updated": len(stale),
        "moves": _moves(stale),
        "edited": None,
        "push": None,
    }
    if window is None or not stale:
        return result
    goal = GoalType(str(window.plan.goal_type))
    changes = []
    for session in stale:
        row, entry, activity = session.row, session.entry, session.activity
        factor, reason = _present_trim(entry)
        index = _own_set(row, entry, activity, session.as_built, goal)
        payload = _rebuild(
            row, entry, activity, factor, reason, window.resolver, goal, index
        )
        changes.append(_change(row, activity, payload))
    adjustment = WeekAdjustment(
        plan=window.plan,
        window=(today, date.fromisoformat(str(window.plan.goal_date))),
        changes=changes,
        unchanged=[],
        untouched=[],
    )
    if not confirm:
        edited = _edited_caveat(repos, adjustment, client)
        return {**result, "status": "preview", "edited": edited}
    push = _apply(repos=repos, adjustment=adjustment, client=client)
    coach = maybe_get_coach() if maybe_get_coach else None
    if coach is not None:
        coach.runtime.active_plan_summary = load_plan_context_summary(
            repos, SOLVER_VERSION
        )
    return {**result, "status": "ok", "push": push}
