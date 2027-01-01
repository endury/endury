"""A plan's coming sessions follow the athlete's thresholds when asked to."""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import MagicMock

import pytest

from endury.intervals.workout_dsl import stored_thresholds
from endury.planner.activity import ensure_registry_loaded, get_activity
from endury.planner.foundations.types import ActivityKey, GoalType, SportType
from endury.planner.macro.capacity import RECOVERY_CEILING_FACTOR
from endury.planning import adjust_week
from endury.planning.adjust_week import TRIM_NOTE, adjust_current_week
from endury.planning.session_card import build_session_payload
from endury.planning.update_targets import (
    _present_trim,
    targets_status,
    update_targets,
)
from endury.planning.wire.sessions import build_commit_session_rows
from endury.training.load import LoadMetricContext
from endury.wiring.container import RepositoryContainer

_TODAY = date(2026, 5, 20)  # a Wednesday
_START = "2026-03-09"
_RACE = "2026-06-14"


def _athlete(ftp: float = 250.0, css: float = 95.0) -> LoadMetricContext:
    return LoadMetricContext(
        running_threshold_pace_min_per_km=4.5,
        running_lthr_bpm=170,
        cycling_ftp_watts=ftp,
        cycling_lthr_bpm=160,
        swim_css_sec_per_100m=css,
        threshold_updated_at=date(2026, 1, 1),
    )


def _card(
    key: str, minutes: float, day: str, athlete: LoadMetricContext, **more: object
) -> dict:
    """A session as the plan builder stores it, built on ``athlete``."""
    return dict(
        build_session_payload(
            get_activity(ActivityKey(key)),
            minutes,
            athlete,
            GoalType.IRONMAN,
            slot_id=f"{key}:{day}",
            session_date=date.fromisoformat(day),
            week_index=10,
            phase_type="build",
            is_recovery_week=False,
            duration_target_minutes=minutes,
            **more,
        )
    )


def _plan(sessions: list[dict], thresholds: dict | None = None) -> RepositoryContainer:
    """A stored Ironman plan holding ``sessions``."""
    solve = {
        "sessions": sessions,
        "phase_calendar": ["build"] * 20,
        "weekly_summary": [],
        "macro_plan": {"weeks": []},
        "request": {
            "races": [{"goal_type": "ironman", "race_date": _RACE, "priority": "A"}],
            "training_start": _START,
            "ambition_level": "moderate",
        },
    }
    repos = RepositoryContainer.in_memory()
    repos.plan.create(
        name="Ironman",
        goal_type="ironman",
        goal_date=_RACE,
        plan_start=_START,
        solve_result_json=json.dumps(solve),
        solver_version="test",
        input_hash="test",
        athlete_state_json=json.dumps({"thresholds": thresholds or {}}),
    )
    repos.plan.bulk_insert_sessions(1, build_commit_session_rows(sessions))
    return repos


def _stored(repos: RepositoryContainer, slot_id: str) -> tuple[dict, dict]:
    """One session as stored: ``(row card, solve entry)``."""
    row = next(r for r in repos.plan.get_sessions(1) if r.slot_id == slot_id)
    solve = json.loads(repos.plan.get_active().solve_result_json)
    entry = next(e for e in solve["sessions"] if e["slot_id"] == slot_id)
    return json.loads(row.workout_json), entry


def _layout(steps: list[dict]) -> list:
    """A card's lengths and repeats, without its targets."""
    return [
        (s["type"], s.get("iterations"), _layout(s["steps"]))
        if s.get("steps")
        else (s["type"], s.get("duration_seconds"), s.get("duration_meters"))
        for s in steps
    ]


@pytest.fixture(autouse=True)
def _registry() -> None:
    ensure_registry_loaded()


@pytest.fixture
def live(monkeypatch) -> dict:
    """The athlete's thresholds on intervals.icu, changeable inside a test."""
    now = {"athlete": _athlete()}
    monkeypatch.setattr(
        adjust_week, "get_planner_load_context", lambda _repos: now["athlete"]
    )
    return now


_RIDE = "bike_threshold:2026-05-21"
_RUN = "run_easy:2026-05-22"


def _week(athlete: LoadMetricContext) -> list[dict]:
    return [
        _card("bike_endurance", 60.0, "2026-05-19", athlete),
        _card("bike_threshold", 75.0, "2026-05-21", athlete),
        _card("run_easy", 60.0, "2026-05-22", athlete),
        _card("bike_long", 180.0, "2026-06-06", athlete),
    ]


def test_nothing_is_offered_while_the_thresholds_stand(live):
    repos = _plan(_week(_athlete()))
    assert targets_status(repos, today=_TODAY) == {"stale": 0, "moves": []}
    before = repos.plan.get_active().solve_result_json

    result = update_targets(repos=repos, client=None, confirm=True, today=_TODAY)

    assert result["status"] == "empty"
    assert repos.plan.get_active().solve_result_json == before


def test_a_new_ftp_puts_every_coming_ride_on_it_and_nothing_else(live):
    old = _week(_athlete())
    repos = _plan(old)
    live["athlete"] = _athlete(ftp=275.0)

    assert targets_status(repos, today=_TODAY) == {
        "stale": 2,
        "moves": ["Ride FTP 250 → 275 W"],
    }
    result = update_targets(repos=repos, client=None, confirm=True, today=_TODAY)

    assert result["status"] == "ok"
    assert result["updated"] == 2
    card, entry = _stored(repos, _RIDE)
    fresh = _card("bike_threshold", 75.0, "2026-05-21", _athlete(ftp=275.0))
    assert card["steps"] == fresh["workout"]["steps"]
    assert _layout(card["steps"]) == _layout(old[1]["workout"]["steps"])
    assert card["steps"] != old[1]["workout"]["steps"]
    assert entry["built_on"] == stored_thresholds(SportType.CYCLING, live["athlete"])
    assert entry["duration_target_minutes"] == 75.0
    # The run's thresholds did not move, and Tuesday's ride is behind us.
    assert _stored(repos, _RUN)[1] == old[2]
    assert _stored(repos, "bike_endurance:2026-05-19")[1] == old[0]
    assert targets_status(repos, today=_TODAY) == {"stale": 0, "moves": []}


def test_a_skipped_session_keeps_its_card(live):
    repos = _plan(_week(_athlete()))
    rows = {r.slot_id: r for r in repos.plan.get_sessions(1)}
    repos.plan.update_session_status(rows[_RIDE].id, 1, "skipped")
    live["athlete"] = _athlete(ftp=275.0)

    assert targets_status(repos, today=_TODAY)["stale"] == 1
    assert (
        update_targets(repos=repos, client=None, confirm=True, today=_TODAY)["updated"]
        == 1
    )
    assert _stored(repos, _RIDE)[1]["built_on"]["ftp_watts"] == 250


def test_a_preview_counts_the_sessions_and_writes_nothing(live):
    repos = _plan(_week(_athlete()))
    live["athlete"] = _athlete(ftp=275.0)
    before = repos.plan.get_active().solve_result_json
    client = MagicMock()
    client.list_events.return_value = []

    result = update_targets(repos=repos, client=client, confirm=False, today=_TODAY)

    assert result == {
        "status": "preview",
        "updated": 2,
        "moves": ["Ride FTP 250 → 275 W"],
        "edited": None,
        "push": None,
    }
    assert repos.plan.get_active().solve_result_json == before
    client.bulk_upsert_events.assert_not_called()


def test_a_shortened_session_stays_shortened(live):
    repos = _plan(_week(_athlete()))
    adjust_current_week(
        repos=repos, reduce_percent=20, confirm=True, client=None, today=_TODAY
    )
    live["athlete"] = _athlete(ftp=275.0)

    update_targets(repos=repos, client=None, confirm=True, today=_TODAY)

    card, entry = _stored(repos, _RIDE)
    trimmed = _card(
        "bike_threshold",
        75.0 * 0.8,
        "2026-05-21",
        _athlete(ftp=275.0),
        trim_note="Trimmed to 80% of plan this week at your request.",
    )
    assert card["steps"] == trimmed["workout"]["steps"]
    assert entry["coaching_intent"] == trimmed["coaching_intent"]
    assert entry["duration_target_minutes"] == 75.0


def test_a_session_stored_without_its_thresholds_is_read_on_the_plans(live):
    """A plan stored before a session recorded what it is built on."""
    sessions = _week(_athlete())
    for session in sessions:
        del session["built_on"]
    plan_thresholds = {
        sport.value: {
            "ftp_watts": None,
            "lthr_bpm": None,
            "threshold_pace_sec_per_km": None,
            "css_sec_per_100m": None,
            **stored_thresholds(sport, _athlete()),
        }
        for sport in (SportType.CYCLING, SportType.RUNNING)
    }
    repos = _plan(sessions, plan_thresholds)
    assert targets_status(repos, today=_TODAY)["stale"] == 0

    live["athlete"] = _athlete(ftp=275.0)
    assert targets_status(repos, today=_TODAY)["stale"] == 2
    update_targets(repos=repos, client=None, confirm=True, today=_TODAY)
    assert _stored(repos, _RIDE)[1]["built_on"]["ftp_watts"] == 275
    assert targets_status(repos, today=_TODAY)["stale"] == 0


def test_the_watch_keeps_its_percentages_and_the_card_catches_up(live):
    repos = _plan(_week(_athlete()))
    live["athlete"] = _athlete(ftp=275.0)
    client = MagicMock()
    client.bulk_upsert_events.side_effect = lambda events: [
        MagicMock(id=index) for index, _ in enumerate(events)
    ]

    result = update_targets(repos=repos, client=client, confirm=True, today=_TODAY)

    assert result["push"]["status"] == "ok"
    sent = {e["external_id"]: e for e in client.bulk_upsert_events.call_args.args[0]}
    ride = sent[f"coachie:1:{_RIDE}"]["description"]
    assert "93-99%" in ride
    assert "102-109%" not in ride


def test_every_moved_threshold_is_named(live):
    repos = _plan(
        [
            *_week(_athlete()),
            _card("swim_endurance", 45.0, "2026-05-23", _athlete()),
        ]
    )
    live["athlete"] = LoadMetricContext(
        running_threshold_pace_min_per_km=4.4,
        running_lthr_bpm=172,
        cycling_ftp_watts=250.0,
        cycling_lthr_bpm=160,
        swim_css_sec_per_100m=93.0,
        threshold_updated_at=date(2026, 5, 19),
    )
    assert targets_status(repos, today=_TODAY) == {
        "stale": 2,
        "moves": [
            "Run threshold pace 4:30 → 4:24 /km",
            "Run threshold heart rate 170 → 172 bpm",
            "Swim CSS 1:35 → 1:33 /100 m",
        ],
    }


def test_without_thresholds_nothing_is_offered(live):
    repos = _plan(_week(_athlete()))
    live["athlete"] = None
    assert targets_status(repos, today=_TODAY) == {"stale": 0, "moves": []}
    assert (
        update_targets(repos=repos, client=None, confirm=True, today=_TODAY)["status"]
        == "empty"
    )


def test_a_swim_stored_without_its_set_keeps_it_at_a_new_css(live):
    """Read on the new CSS, a stored swim's layout fits none of its sets."""
    day = "2026-05-23"
    stored = _card("swim_drill", 45.0, day, _athlete(), set_index=2)
    del stored["built_on"], stored["set_index"]
    css = {"swimming": stored_thresholds(SportType.SWIMMING, _athlete())}
    repos = _plan([stored], css)
    live["athlete"] = _athlete(css=90.0)

    update_targets(repos=repos, client=None, confirm=True, today=_TODAY)

    card, entry = _stored(repos, f"swim_drill:{day}")
    fresh = _card("swim_drill", 45.0, day, _athlete(css=90.0), set_index=2)
    assert entry["set_index"] == 2
    assert card["steps"] == fresh["workout"]["steps"]


@pytest.mark.parametrize(
    ("factor", "reason"),
    [
        (RECOVERY_CEILING_FACTOR, "in your first week back"),
        (0.8, "in your second week back"),
        (0.85, "at your request"),
    ],
)
def test_every_trim_the_app_writes_is_read_back_from_its_sentence(factor, reason):
    """The update keeps a session's trim, which only its intent records."""
    note = TRIM_NOTE.format(percent=round(factor * 100), reason=reason)
    entry = {"coaching_intent": f"Easy aerobic running. {note}"}
    assert _present_trim(entry) == (factor, reason)
    assert _present_trim({"coaching_intent": "Easy aerobic running."}) == (1.0, "")
