"""Rotating sets: a recurring session type cycles through its set schemes."""

from __future__ import annotations

import re
from dataclasses import fields
from datetime import date, timedelta

import pytest

from endury.planner.activity import ensure_registry_loaded, get_activity
from endury.planner.activity.materialize import (
    assignment_target_tss,
    workout_total_meters,
)
from endury.planner.activity.sets import (
    SET_SCHEMES,
    set_index,
    set_occurrences,
    with_set,
)
from endury.planner.activity.shapes.land import IntervalPiecewiseActivity
from endury.planner.foundations.types import ActivityAssignment, ActivityKey
from endury.training.workout import StructuredWorkout

ensure_registry_loaded()

#: A set keeps the session within this many minutes of its planned length.
_FILL_MINUTES = 8.0
#: ... and within this share of the first set's load per minute.
_LOAD_PER_MINUTE = 0.15
#: A set's shortest card is at most this much longer than the first set's,
#: so a session booked under the card's range still renders honestly: the
#: card-honesty grid's own margin over a floor booking (test_card_honesty).
_SHORTEST_MINUTES = 0.5

_SETS = [
    (key, number)
    for key, schemes in SET_SCHEMES.items()
    for number in range(1, len(schemes) + 1)
]


@pytest.mark.parametrize("key", list(SET_SCHEMES))
def test_every_override_is_a_field_of_its_card(key: ActivityKey) -> None:
    for scheme in SET_SCHEMES[key]:
        card = scheme.get("shape", type(get_activity(key)))
        overrides = set(scheme) - {"shape"}
        names = {f.name for f in fields(card)}
        assert overrides <= names, sorted(overrides - names)


def test_a_shaped_set_is_the_same_session_type_in_intervals() -> None:
    tempo = get_activity(ActivityKey.BIKE_TEMPO)
    for number in (1, 2):
        blocks = with_set(tempo, number)
        assert isinstance(blocks, IntervalPiecewiseActivity)
        assert (blocks.key, blocks.family, blocks.hardness) == (
            tempo.key,
            tempo.family,
            tempo.hardness,
        )


def test_the_first_occurrence_and_a_card_without_sets_keep_the_card() -> None:
    threshold = get_activity(ActivityKey.BIKE_THRESHOLD)
    easy = get_activity(ActivityKey.RUN_EASY)
    assert with_set(threshold, 0) is threshold
    assert with_set(easy, 5) is easy


def test_occurrences_cycle_through_every_set_and_back() -> None:
    threshold = get_activity(ActivityKey.RUN_THRESHOLD)
    schemes = SET_SCHEMES[ActivityKey.RUN_THRESHOLD]
    for number, scheme in enumerate(schemes, 1):
        varied = with_set(threshold, number)
        assert {name: getattr(varied, name) for name in scheme} == dict(scheme)
    assert with_set(threshold, len(schemes) + 1) is threshold


def test_occurrences_count_each_type_in_date_order() -> None:
    monday = date(2026, 1, 5)

    def at(day: int, slot: str, key: ActivityKey) -> ActivityAssignment:
        return ActivityAssignment(slot, monday + timedelta(days=day), key, 1.0)

    plan = [
        at(8, "c", ActivityKey.SWIM_CSS),
        at(1, "a", ActivityKey.SWIM_CSS),
        at(1, "b", ActivityKey.BIKE_THRESHOLD),
        at(15, "d", ActivityKey.SWIM_CSS),
    ]
    assert set_occurrences(plan) == {"a": 0, "b": 0, "c": 1, "d": 2}


@pytest.mark.parametrize("key", [*SET_SCHEMES, ActivityKey.RUN_EASY])
def test_a_sessions_set_index_names_the_set_its_card_is_on(key: ActivityKey) -> None:
    """A stored plan keeps the index: it builds the card the count built (R-ACT-024)."""
    card = get_activity(key)
    sets = len(SET_SCHEMES.get(key, ()))
    for occurrence in range(3 * sets + 3):
        index = set_index(key, occurrence)
        assert 0 <= index <= sets
        assert set_index(key, index) == index
        assert with_set(card, index) == with_set(card, occurrence)


def test_a_set_index_wraps_and_a_ladder_holds_its_last_set() -> None:
    ladder = [set_index(ActivityKey.BIKE_LONG_SWEET_SPOT, n) for n in range(7)]
    assert ladder == [0, 1, 2, 3, 4, 4, 4]
    wrapping = [set_index(ActivityKey.BIKE_THRESHOLD, n) for n in range(6)]
    assert wrapping == [0, 1, 2, 0, 1, 2]


def test_a_replan_goes_on_with_the_next_set() -> None:
    """The sessions behind a replan count, so the rotation does not restart."""
    plan = [
        ActivityAssignment("a", date(2026, 3, 2), ActivityKey.SWIM_CSS, 1.0),
        ActivityAssignment("b", date(2026, 3, 3), ActivityKey.BIKE_THRESHOLD, 1.0),
        ActivityAssignment("c", date(2026, 3, 9), ActivityKey.SWIM_CSS, 1.0),
    ]
    before = {ActivityKey.SWIM_CSS: 4, ActivityKey.RUN_TEMPO: 2}
    assert set_occurrences(plan, before) == {"a": 4, "b": 0, "c": 5}
    assert before == {ActivityKey.SWIM_CSS: 4, ActivityKey.RUN_TEMPO: 2}


@pytest.mark.parametrize("minutes", [240, 255])
def test_the_sweet_spot_long_ride_never_loses_work_along_the_rotation(
    minutes: int,
) -> None:
    """At the Ironman's booking each ride holds at least the last one's work.

    A build holds up to eight of these rides, more than the card has sets.
    """
    first = get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT)
    work = []
    for number in range(len(SET_SCHEMES[ActivityKey.BIKE_LONG_SWEET_SPOT]) + 4):
        ride = with_set(first, number)
        tss = assignment_target_tss(ride, minutes / 60.0, None)
        hardest = max(intensity for _, intensity in ride.segments(tss))
        work.append(sum(length for length, i in ride.segments(tss) if i == hardest))
    assert work == sorted(work), [round(m) for m in work]


def test_the_sweet_spot_long_ride_stays_on_its_last_set() -> None:
    """Its sets are a ladder: after the last one the ride does not start over."""
    ride = get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT)
    last = len(SET_SCHEMES[ActivityKey.BIKE_LONG_SWEET_SPOT])
    assert with_set(ride, last) != ride
    for number in (last + 1, last + 3):
        assert with_set(ride, number) == with_set(ride, last)


def test_the_sweet_spot_long_ride_never_loses_work_in_a_maintenance_block() -> None:
    """Its rides are shorter and still growing: 112 min, 124 min, then 150 min.

    The case that found it (2026-12-25): two reps of the second set held
    25 min of sweet spot after the first ride's 31.
    """
    first = get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT)
    work = []
    for number, minutes in enumerate((112, 124, 150, 150, 150, 150)):
        ride = with_set(first, number)
        tss = assignment_target_tss(ride, minutes / 60.0, None)
        hardest = max(intensity for _, intensity in ride.segments(tss))
        work.append(sum(length for length, i in ride.segments(tss) if i == hardest))
    assert work == sorted(work), [round(m) for m in work]


@pytest.mark.parametrize("minutes", [92, 96, 100, 104])
def test_the_sweet_spot_long_rides_second_set_fits_a_short_ride(minutes: int) -> None:
    """The second set's three reps still make a card as long as the ride.

    The case that found it (2026-12-25): with reps of 9.7 min at least, a
    ride booked at 92 min got a 102.5 min card.
    """
    ride = with_set(get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT), 1)
    tss = assignment_target_tss(ride, minutes / 60.0, None)
    length = sum(length for length, _ in ride.segments(tss))
    assert length == pytest.approx(minutes, abs=0.5)


def _sweet_spot_blocks(number: int, minutes: float) -> tuple[int, float, float]:
    """The long ride's card on one set: blocks, minutes each, minutes between."""
    ride = with_set(get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT), number)
    card = ride.build(assignment_target_tss(ride, minutes / 60.0, None)).model_dump()
    repeat = next(step for step in card["steps"] if step["type"] == "repeat")
    block, between = (
        next(
            s["duration"]["value_seconds"] for s in repeat["steps"] if s["type"] == kind
        )
        / 60.0
        for kind in ("interval", "recovery")
    )
    return repeat["iterations"], block, between


@pytest.mark.parametrize("number", [2, 3, 4])
@pytest.mark.parametrize("minutes", [92, 96, 100, 107, 113, 120, 126, 130, 134, 140])
def test_the_sweet_spot_long_rides_long_blocks_come_in_twos_on_a_short_ride(
    number: int, minutes: int
) -> None:
    """A ride too short for two full blocks keeps both and rides less between.

    The case that found it (2026-12-28): the half-Ironman plan's third ride,
    2 x 20 min in 133 min, came back from a 5 % trim as one block of 24 min,
    and a lighter athlete's plan booked that single block untrimmed. The card
    is as long as the ride down to the shortest booking, as the second set's.
    """
    ride = with_set(get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT), number)
    tss = assignment_target_tss(ride, minutes / 60.0, None)
    assert _sweet_spot_blocks(number, minutes)[0] == 2
    assert ride.duration_minutes_exact(tss) == pytest.approx(minutes, abs=0.5)


@pytest.mark.parametrize(
    ("number", "minutes", "block", "between"),
    [(2, 131, 20.0, 28.0), (3, 139, 22.0, 30.0), (4, 145, 25.0, 30.0)],
)
def test_the_sweet_spot_long_rides_long_blocks_keep_their_rest_line(
    number: int, minutes: int, block: float, between: float
) -> None:
    """The shortest ride that held two full blocks is the card it was.

    Its point and the longest block's fix the line, so every longer card is
    as it was too.
    """
    assert _sweet_spot_blocks(number, minutes) == (
        2,
        pytest.approx(block),
        pytest.approx(between),
    )


@pytest.mark.parametrize(
    "rides",
    [
        (107, 107, 117, 129, 142),  # half-Ironman, longest recent ride 45 min
        (100, 105, 113, 125, 128),  # half-Ironman on 0.6 of the weekly hours
        (107, 107, 120, 132),  # maintenance block, longest recent ride 60 min
        (107, 107, 107, 107, 107),  # maintenance block under a weekly cap of 7 h
    ],
)
def test_the_sweet_spot_long_ride_never_loses_work_on_a_lighter_plan(
    rides: tuple[int, ...],
) -> None:
    """From the third ride on each holds more sweet spot than the one before.

    The case that found it (2026-12-28): 30, 30, then 23 and 26 min. The
    second set holds half a minute less than the first at 107 min.
    """
    first = get_activity(ActivityKey.BIKE_LONG_SWEET_SPOT)
    work = []
    for number, minutes in enumerate(rides):
        ride = with_set(first, number)
        tss = assignment_target_tss(ride, minutes / 60.0, None)
        hardest = max(intensity for _, intensity in ride.segments(tss))
        work.append(sum(length for length, i in ride.segments(tss) if i == hardest))
    assert work[1:] == sorted(work[1:]), [round(m) for m in work]
    assert work[2] > max(work[:2]), [round(m) for m in work]


def test_the_ironman_long_runs_finish_changes_every_time() -> None:
    """Three steps up to race pace first, then two, then four."""
    run = get_activity(ActivityKey.RUN_LONG_IM_PROGRESSION)
    steps = [
        len(with_set(run, n).segments((run.tss_min + run.tss_max) / 2))
        for n in range(4)
    ]
    assert steps[0] == steps[3]
    assert len(set(steps[:3])) == 3


def _drill_card(number: int) -> StructuredWorkout:
    drill = with_set(get_activity(ActivityKey.SWIM_DRILL), number)
    return drill.build(assignment_target_tss(drill, 47.0 / 60.0, None))


def test_the_drill_swim_has_four_cards_of_one_length() -> None:
    """The four drills together first, then one focus a session."""
    cards = [_drill_card(number) for number in range(4)]
    assert len({card.to_json() for card in cards}) == 4
    assert len({workout_total_meters(card.steps) for card in cards}) == 1


@pytest.mark.parametrize("number", range(4))
def test_every_drill_card_explains_its_drill(number: int) -> None:
    """R-DU-005, and the lead clause without a digit is the watch's label."""
    drill_set = next(s for s in _drill_card(number).steps if s.type == "repeat")
    assert drill_set.steps is not None
    cue = drill_set.steps[0].description
    assert cue is not None
    assert "freestyle" in cue.lower()
    assert "Focus on the cue, not pace." in cue
    label = re.split("[:—]", cue)[0]
    assert "drill" in label
    assert not any(char.isdigit() for char in label)


@pytest.mark.parametrize(
    ("key", "number"),
    [
        (key, number)
        for key in (
            ActivityKey.RUN_TEMPO,
            ActivityKey.RUN_THRESHOLD,
            ActivityKey.RUN_PROGRESSION,
        )
        for number in range(len(SET_SCHEMES[key]) + 1)
    ],
)
def test_a_pace_led_runs_easy_parts_are_a_jog(key: ActivityKey, number: int) -> None:
    """Shown as a pace, anything under the recovery run's intensity is a walk."""
    jog = get_activity(ActivityKey.RUN_RECOVERY).intensity_factor
    run = with_set(get_activity(key), number)
    slowest = min(i for _, i in run.segments((run.tss_min + run.tss_max) / 2.0))
    assert slowest >= jog


def test_the_aerobic_tempo_run_cools_down_alike_in_every_set() -> None:
    """Heart rate leads it, so the pace shown beside must not change by the set."""
    first = get_activity(ActivityKey.RUN_AEROBIC_TEMPO)
    cooldowns = {
        with_set(first, number).if_cooldown
        for number in range(len(SET_SCHEMES[ActivityKey.RUN_AEROBIC_TEMPO]) + 1)
    }
    assert cooldowns == {first.if_cooldown}


@pytest.mark.parametrize(("key", "number"), _SETS)
def test_a_set_keeps_the_sessions_length_and_close_to_its_load(
    key: ActivityKey, number: int
) -> None:
    """Over the card's whole range, so a rotation never resizes a session."""
    first = get_activity(key)
    varied = with_set(first, number)
    low = first.duration_minutes_exact(first.tss_min)
    high = first.duration_minutes_exact(first.tss_max)
    minutes = low
    while minutes <= high:
        tss_first = assignment_target_tss(first, minutes / 60.0, None)
        tss_varied = assignment_target_tss(varied, minutes / 60.0, None)
        length = varied.duration_minutes_exact(tss_varied)
        assert abs(length - minutes) <= _FILL_MINUTES, (minutes, length)
        per_minute_first = first.achieved_tss(tss_first) / (
            first.duration_minutes_exact(tss_first)
        )
        per_minute_varied = varied.achieved_tss(tss_varied) / length
        drift = per_minute_varied / per_minute_first - 1.0
        assert abs(drift) <= _LOAD_PER_MINUTE, (minutes, round(drift, 3))
        minutes += 2.5


def _shortest_card(activity) -> float:
    return min(
        activity.duration_minutes_exact(
            assignment_target_tss(activity, minutes / 60.0, None)
        )
        for minutes in range(10, 120)
    )


@pytest.mark.parametrize(("key", "number"), _SETS)
def test_a_set_reaches_down_to_the_first_sets_shortest_card(
    key: ActivityKey, number: int
) -> None:
    """A low-volume booking below the card's range must not grow with the set."""
    first = get_activity(key)
    shortest = _shortest_card(with_set(first, number))
    assert shortest <= _shortest_card(first) + _SHORTEST_MINUTES, shortest
