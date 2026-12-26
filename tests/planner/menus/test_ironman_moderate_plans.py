"""What the moderate Ironman menu books, read off whole plans (R-SESS-B-006).

The menu's windows, groups and ramps only show their effect in a plan, so
each rule here is asserted on whole plans: lengths from 22 to 36 weeks for the
default athlete, with three and four PEAK load weeks and a recovery week that
opens the PEAK (26, 31), plus the shortest one for a lighter athlete, whose
long swim enters the build lowest. The cases that found them (2026-12-24):
the Sunday run fell from 155 to 60 min five weeks out and grew again into
the taper, a recovery week ran 75 min after a 76-min long run, the bike test
followed the biggest weekend by one rest day, and no swim held race effort.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from datetime import date, timedelta
from itertools import pairwise

import pytest

from endury.planner.activity.materialize import (
    assignment_target_tss,
    materialized_swim_meters,
)
from endury.planner.activity.registry import ensure_registry_loaded, get_activity
from endury.planner.activity.sets import SET_SCHEMES, set_occurrences, with_set
from endury.planner.foundations.request import PlanRequest
from endury.planner.foundations.types import (
    ActivityFamily,
    ActivityKey,
    AmbitionLevel,
    GoalType,
    PhaseType,
    RaceGoal,
    SportType,
    WeekMode,
)
from endury.planner.pipeline import default_profile_for, generate_plan

_START = date(2026, 6, 1)  # a Monday
_TUE, _WED, _THU, _FRI, _SAT, _SUN = range(1, 7)
_BEFORE_PEAK = (PhaseType.BASE, PhaseType.BUILD)
#: The QP books on a 5-minute grid and may round a long swim up one step.
_GRID_MIN = 5.0


@dataclasses.dataclass(frozen=True)
class _Session:
    """One booked session as its card shows it."""

    slot: str
    key: ActivityKey
    sport: SportType
    family: ActivityFamily
    day: int
    minutes: float
    metres: int
    segments: tuple[tuple[float, float], ...]
    hard_minutes: float


@dataclasses.dataclass(frozen=True)
class _Plan:
    """A plan's weeks as (phase, mode) and the sessions each books."""

    weeks: list[tuple[PhaseType, WeekMode]]
    sessions: dict[int, list[_Session]]

    def indices(self, mode: WeekMode, *phases: PhaseType) -> list[int]:
        return [
            i
            for i, (phase, m) in enumerate(self.weeks)
            if m == mode and (not phases or phase in phases)
        ]

    def on(self, week: int, day: int, sport: SportType) -> list[_Session]:
        return [s for s in self.sessions[week] if s.day == day and s.sport == sport]

    def tests(self, week: int) -> dict[ActivityKey, int]:
        """The week's fitness tests and their weekdays."""
        return {
            s.key: s.day for s in self.sessions[week] if s.family == ActivityFamily.TEST
        }

    def sunday_run(self, week: int) -> float:
        return sum(s.minutes for s in self.on(week, _SUN, SportType.RUNNING))


def _build(weeks: int, volume: float) -> _Plan:
    """The default athlete at *volume* of its hours and its longest sessions."""
    ensure_registry_loaded()
    athlete = default_profile_for(GoalType.IRONMAN, AmbitionLevel.MODERATE)
    athlete = dataclasses.replace(
        athlete,
        sports={
            sport: dataclasses.replace(
                state,
                recent_weekly_hours=state.recent_weekly_hours * volume,
                longest_recent_min={
                    f: round(m * volume) for f, m in state.longest_recent_min.items()
                },
            )
            for sport, state in athlete.sports.items()
        },
    )
    race = _START + timedelta(weeks=weeks, days=-1)
    result = generate_plan(
        PlanRequest(
            goals=[RaceGoal(GoalType.IRONMAN, race, "A")],
            training_start=_START,
            ambition=AmbitionLevel.MODERATE,
            athlete=athlete,
        )
    )
    placed = {s.slot_id: s for s in result.sessions}
    occurrences = set_occurrences(result.assignments)
    sessions: dict[int, list[_Session]] = defaultdict(list)
    for a in result.assignments:
        activity = with_set(get_activity(a.activity_key), occurrences[a.slot_id])
        tss = assignment_target_tss(activity, a.target_hours, None)
        minutes = a.target_hours * 60
        swims = activity.sport == SportType.SWIMMING
        metres = (
            materialized_swim_meters(activity, a.target_hours, None) if swims else 0
        )
        session = placed[a.slot_id]
        assert session.slot_name is not None
        sessions[session.week].append(
            _Session(
                slot=session.slot_name,
                key=a.activity_key,
                sport=activity.sport,
                family=activity.family,
                day=a.date.weekday(),
                minutes=minutes,
                metres=metres or 0,
                segments=tuple(activity.segments(tss)),
                hard_minutes=activity.tid_fractions(tss).z_high * minutes,
            )
        )
    return _Plan(
        weeks=[(w.phase, w.mode) for w in result.phase_plan.weeks], sessions=sessions
    )


_LENGTHS = (22, 24, 26, 28, 29, 31, 33, 36)


# Module-scoped, so pytest runs one plan's tests together and builds it once.
@pytest.fixture(
    scope="module",
    params=[*((weeks, 1.0) for weeks in _LENGTHS), (22, 0.85)],
    ids=lambda p: f"{p[0]}wk-{p[1]}",
)
def plan(request) -> _Plan:
    return _build(*request.param)


def _longest_run_before(plan: _Plan, week: int) -> float:
    """The longest long run booked before *week*, in minutes."""
    return max(
        s.minutes
        for w in range(week)
        for s in plan.sessions[w]
        if s.sport == SportType.RUNNING and s.family == ActivityFamily.LONG
    )


def test_the_last_peak_weekend_keeps_a_long_run(plan):
    """The last PEAK load week runs long on Sunday behind a short brick.

    Its long run is the plan's last of nearly two hours, so no Sunday run
    grows from it into the taper.
    """
    last = plan.indices(WeekMode.LOAD, PhaseType.PEAK)[-1]
    (long_run,) = plan.on(last, _SUN, SportType.RUNNING)
    assert long_run.key == ActivityKey.RUN_LONG
    assert 105 <= long_run.minutes <= 120
    (ride,) = plan.on(last, _SAT, SportType.CYCLING)
    (brick,) = plan.on(last, _SAT, SportType.RUNNING)
    assert ride.minutes <= 245
    assert brick.key == ActivityKey.RUN_BRICK_IM_TEMPO
    assert brick.minutes <= 35

    later = [plan.sunday_run(w) for w in range(last, len(plan.weeks))]
    tapering = [
        run
        for run, (_, mode) in zip(later, plan.weeks[last:], strict=True)
        if mode != WeekMode.RACE
    ]
    assert tapering == sorted(tapering, reverse=True)


def test_the_build_brick_opens_one_step_above_the_base_brick(plan):
    """A short run off the bike grows to 35 min over the first two build weeks."""
    bricks = {
        w: sum(s.minutes for s in plan.sessions[w] if s.slot.endswith("_sat_brick"))
        for w in plan.indices(WeekMode.LOAD, *_BEFORE_PEAK)
    }
    base = plan.indices(WeekMode.LOAD, PhaseType.BASE)[-1]
    first, second, *rest = plan.indices(WeekMode.LOAD, PhaseType.BUILD)
    assert bricks[base] < bricks[first] <= bricks[base] + 8
    assert bricks[first] < bricks[second] == pytest.approx(35)
    assert all(bricks[w] == pytest.approx(35) for w in rest)


def test_race_week_holds_one_strides_run(plan):
    race = plan.indices(WeekMode.RACE)[-1]
    strides = [s for s in plan.sessions[race] if s.key == ActivityKey.RUN_STRIDES]
    assert [s.day for s in strides] == [_TUE]


def test_the_opening_tests_leave_a_day_between_bike_and_run(plan):
    tests = plan.tests(0)
    gap = tests[ActivityKey.RUN_THRESHOLD_TEST] - tests[ActivityKey.BIKE_FTP_TEST]
    assert gap >= 2
    (between,) = plan.on(0, _WED, SportType.CYCLING)
    assert between.key == ActivityKey.BIKE_ENDURANCE
    assert not plan.on(0, _THU, SportType.CYCLING)


def test_a_build_test_week_tests_late_on_rested_legs(plan):
    """The block's biggest weekend is three easy days old before a leg test."""
    for week in plan.indices(WeekMode.RECOVERY, PhaseType.BUILD):
        if not plan.tests(week):
            continue
        layout = {(s.day, s.key) for s in plan.sessions[week]}
        assert layout == {
            (_TUE, ActivityKey.RUN_EASY),
            (_TUE, ActivityKey.SWIM_RECOVERY),
            (_WED, ActivityKey.BIKE_ENDURANCE),
            (_THU, ActivityKey.SWIM_CSS_TEST),
            (_FRI, ActivityKey.BIKE_FTP_TEST),
            (_SAT, ActivityKey.BIKE_ENDURANCE),
            (_SUN, ActivityKey.RUN_THRESHOLD_TEST),
        }


def test_a_base_test_week_keeps_its_days(plan):
    """A base recovery week follows a smaller weekend and tests from Tuesday."""
    tested = [
        t
        for w in plan.indices(WeekMode.RECOVERY, PhaseType.BASE)
        if (t := plan.tests(w))
    ]
    assert tested
    for tests in tested:
        assert tests == {
            ActivityKey.BIKE_FTP_TEST: _TUE,
            ActivityKey.RUN_THRESHOLD_TEST: _THU,
            ActivityKey.SWIM_CSS_TEST: _FRI,
        }


def test_a_recovery_sunday_run_is_three_quarters_of_the_longest(plan):
    """Base and build recovery weeks ease the Sunday run (R-SESS-034)."""
    for week in plan.indices(WeekMode.RECOVERY, *_BEFORE_PEAK):
        if ActivityKey.RUN_THRESHOLD_TEST in {
            s.key for s in plan.on(week, _SUN, SportType.RUNNING)
        }:
            continue
        longest = _longest_run_before(plan, week)
        assert plan.sunday_run(week) <= 0.75 * longest + 1e-6, week


def test_a_base_recovery_week_rides_easy_on_wednesday(plan):
    for week in plan.indices(WeekMode.RECOVERY, PhaseType.BASE):
        (ride,) = plan.on(week, _WED, SportType.CYCLING)
        assert ride.key == ActivityKey.BIKE_ENDURANCE
        assert ride.minutes <= 50


def test_a_build_vo2max_ride_holds_its_work(plan):
    """A VO2max card carries at least a quarter of an hour of hard riding."""
    rides = [
        s
        for w in plan.indices(WeekMode.LOAD, PhaseType.BUILD)
        for s in plan.sessions[w]
        if s.key == ActivityKey.BIKE_VO2MAX
    ]
    assert rides
    assert all(s.hard_minutes >= 15 for s in rides)


def test_the_sweet_spot_long_ride_keeps_its_work_on_the_last_set(plan):
    """From the step onto the card's last set on, no ride holds less work.

    The fifth such ride is on the last set and later ones stay on it. The
    case that found it (2026-12-25): the sixth ride of a 31-week plan went
    back to the first set, 59 min of sweet spot after 81.
    """
    rides = [
        s.segments
        for w in sorted(plan.sessions)
        for s in plan.sessions[w]
        if s.key == ActivityKey.BIKE_LONG_SWEET_SPOT
    ]
    work = [
        sum(minutes for minutes, i in ride if i == max(i for _, i in ride))
        for ride in rides
    ]
    late = work[len(SET_SCHEMES[ActivityKey.BIKE_LONG_SWEET_SPOT]) - 1 :]
    assert late == sorted(late), [round(minutes) for minutes in work]


def _race_effort_metres(swim: _Session) -> float:
    """The metres of a swim's card between 0.92 and 0.98 of CSS."""
    css = 120.0  # sec/100 m, the planner's default; it cancels out of the share
    speed = [(m * 60 / (css / i) * 100, i) for m, i in swim.segments]
    return sum(metres for metres, i in speed if 0.92 <= i <= 0.98)


def _friday_swims(plan: _Plan, *phases: PhaseType) -> dict[int, _Session]:
    return {
        w: swim
        for w in plan.indices(WeekMode.LOAD, *phases)
        for swim in plan.on(w, _FRI, SportType.SWIMMING)
        if swim.family == ActivityFamily.LONG
    }


def test_the_rehearsal_swim_holds_race_effort_over_race_distance(plan):
    (rehearsal,) = [
        s
        for w in plan.indices(WeekMode.LOAD, PhaseType.PEAK)
        for s in plan.sessions[w]
        if "swim_race_distance" in s.slot
    ]
    assert rehearsal.metres >= 3800
    assert _race_effort_metres(rehearsal) >= 1500


def test_some_build_long_swims_hold_race_effort(plan):
    """Race effort comes on alternate Fridays, never two weeks in a row.

    The build's first long swim stays easy: the race-effort card holds its
    whole set from 2,600 m, a jump from the base swim of a short plan.
    """
    swims = _friday_swims(plan, PhaseType.BUILD)
    race_effort = [w for w, s in swims.items() if _race_effort_metres(s) >= 1500]
    assert race_effort
    assert min(swims) not in race_effort
    assert all(later - earlier >= 2 for earlier, later in pairwise(race_effort))


def test_the_long_swim_leaves_race_distance_to_the_peak(plan):
    build = _friday_swims(plan, PhaseType.BUILD)
    assert max(s.metres for s in build.values()) <= 3500
    race_distance = [
        s for week in plan.sessions.values() for s in week if s.metres >= 3800
    ]
    assert 1 <= len(race_distance) <= 5


def test_the_long_swim_grows_by_its_step(plan):
    """Each load week's long swim is at most one step above the one before it.

    The step is the ramp's (R-SESS-013), 10 % or 4 minutes; the
    rehearsal alone may pass it (R-SESS-023).
    """
    swims = list(_friday_swims(plan).values())
    jumps = [
        (round(before.minutes), round(after.minutes))
        for before, after in pairwise(swims)
        if "swim_race_distance" not in after.slot
        and after.minutes > before.minutes + max(0.10 * before.minutes, 4.0) + _GRID_MIN
    ]
    assert jumps == []


def test_the_taper_friday_swim_steps_down_twice(plan):
    """The long swim falls to 2,600 m, still with race effort, then 1,800 m."""
    first, second = (
        swim
        for w in plan.indices(WeekMode.TAPER)
        for swim in plan.on(w, _FRI, SportType.SWIMMING)
    )
    assert (first.metres, second.metres) == (2600, 1800)
    assert _race_effort_metres(first) >= 1500


def test_the_quality_swim_keeps_its_length_into_the_peak(plan):
    """The PEAK's Wednesday swims are no shorter on average than the build's."""
    build, peak = (
        [
            swim.metres
            for w in plan.indices(WeekMode.LOAD, phase)
            for swim in plan.on(w, _WED, SportType.SWIMMING)
        ]
        for phase in (PhaseType.BUILD, PhaseType.PEAK)
    )
    assert sum(peak) / len(peak) >= sum(build) / len(build)


def test_a_recovery_week_keeps_near_half_its_swim(plan):
    """A recovery week swims at least 0.45 of the load week before, in base half."""
    loads = plan.indices(WeekMode.LOAD)

    def metres(week: int) -> int:
        return sum(s.metres for s in plan.sessions[week])

    for week in plan.indices(WeekMode.RECOVERY):
        before = max(w for w in loads if w < week)
        share = 0.5 if plan.weeks[week][0] == PhaseType.BASE else 0.45
        assert metres(week) >= share * metres(before), week
