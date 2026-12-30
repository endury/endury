"""Every rotating set over its whole range of lengths, not only the booked ones.

A card's shape comes out of ranges and tie-breaks, so it can change a great
deal one minute away from any length a plan books today, and an athlete meets
that minute when a week is trimmed or their hours differ. Each set of each
type in ``SET_SCHEMES`` is built at every whole booked minute between the
shortest and the longest at which its card is as long as the booking, and:

* one more booked minute never loses work (beyond a rep-count step) and never
  adds a whole block's worth of it;
* the number of work blocks does not change and change back within a few
  minutes at a loss of work (swims step in 50 and 100 m and are left out);
* the card stays near its booking, more closely at the lengths the plans on
  offer book;
* the long sweet-spot ride never holds less work than the plan's last one;
* a session trimmed by 20 % keeps a floor share of its work.

``KNOWN`` holds what breaks these rules today. It may shrink, never grow: a
listed case that no longer occurs fails the test until its row is removed.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import groupby
from typing import NamedTuple

import pytest

from devtools.planner._shared.scenarios import SCENARIOS
from endury.planner import generate_plan
from endury.planner.activity import ensure_registry_loaded, get_activity
from endury.planner.activity.materialize import assignment_target_tss
from endury.planner.activity.sets import (
    SET_SCHEMES,
    set_index,
    set_occurrences,
    with_set,
)
from endury.planner.activity.shapes.base import ActivityDefinition
from endury.planner.activity.shapes.land import OverUnderActivity
from endury.planner.foundations.types import ActivityKey
from endury.planner.sessions.menus import BLUEPRINTS

ensure_registry_loaded()

#: A rep-count step may give up this much work for one more booked minute.
_WORK_FALL = 1.0
#: One more booked minute adds less than this much work.
_WORK_JUMP = 10.0
#: A block count is flipping when it lasts at most this many minutes between
#: two stretches of another count.
_FLIP_MINUTES = 5
#: ... and a change into or out of it loses more work than this.
_FLIP_LOSS = 0.1
#: The furthest a card is from its booking anywhere in its range.
_RANGE_MINUTES = 6.0
#: ... and at a length a plan on offer books: the swims' distance steps.
_BOOKED_MINUTES = 2.5
#: A plan's booking is matched to a ``KNOWN`` row within this many minutes.
_BOOKED_MATCH = 0.1

#: The share of its work a session keeps, at least, when its booking is cut by
#: 20 % (warm-up and cool-down do not shrink): each booked type's smallest
#: share, rounded down to 5 %.
_TRIM = 0.8
_TRIM_FLOORS = {
    ActivityKey.BIKE_TEMPO: 0.55,
    ActivityKey.BIKE_SWEET_SPOT: 0.60,
    ActivityKey.BIKE_LONG_SWEET_SPOT: 0.65,
    ActivityKey.BIKE_THRESHOLD: 0.50,
    ActivityKey.BIKE_OVER_UNDER: 0.60,
    ActivityKey.BIKE_VO2MAX: 0.55,
    ActivityKey.BIKE_HILL_CLIMB: 0.55,
    ActivityKey.RUN_TEMPO: 0.55,
    ActivityKey.RUN_AEROBIC_TEMPO: 0.35,
    ActivityKey.RUN_THRESHOLD: 0.60,
    ActivityKey.RUN_HILL_REPEATS: 0.60,
    ActivityKey.RUN_PROGRESSION: 0.40,
    ActivityKey.RUN_LONG_PROGRESSION: 0.70,
    ActivityKey.RUN_LONG_IM_PROGRESSION: 0.70,
    ActivityKey.SWIM_DRILL: 0.55,
    ActivityKey.SWIM_CSS: 0.55,
    ActivityKey.SWIM_THRESHOLD: 0.60,
}

_SWIMS = {ActivityKey.SWIM_DRILL, ActivityKey.SWIM_CSS, ActivityKey.SWIM_THRESHOLD}


class Known(NamedTuple):
    """One accepted breach: a rule, a card and the booked minutes it covers.

    For ``falls`` and ``jumps`` a minute is the one the extra minute is added
    to; for ``flip`` the minutes on the odd block count; for ``booked`` a
    plan's booking. ``first`` to ``last``, whole minutes, all have to occur.
    """

    rule: str
    key: ActivityKey
    number: int
    first: float
    last: float
    athlete: str


_LONG_SS = ActivityKey.BIKE_LONG_SWEET_SPOT
_OVER_UNDER = ActivityKey.BIKE_OVER_UNDER
_SS = ActivityKey.BIKE_SWEET_SPOT
_RUN_THRESHOLD = ActivityKey.RUN_THRESHOLD

# fmt: off
#: What breaks a rule today. It may shrink, never grow.
KNOWN = (
    Known("falls", _LONG_SS, 0, 183, 183, "a minute more: 50 min of work, not 40 back"),
    Known("falls", _LONG_SS, 0, 254, 254, "255 min holds 59 min of work, 254 holds 70"),
    Known("falls", _LONG_SS, 0, 259, 259, "260 min holds 60 min of work, 259 holds 70"),
    Known("falls", _LONG_SS, 1, 181, 181, "182 min holds 39 min of work, 181 holds 46"),
    Known("falls", _LONG_SS, 1, 184, 184, "185 min holds 39 min of work, 184 holds 46"),
    Known("falls", _LONG_SS, 1, 232, 232, "233 min holds 52 min of work, 232 holds 59"),
    Known("falls", _LONG_SS, 1, 282, 282, "283 min holds 65 min of work, 282 holds 72"),
    Known("falls", _LONG_SS, 2, 218, 218, "219 min holds 48 min of work, 218 holds 63"),
    Known("falls", _LONG_SS, 3, 216, 216, "217 min holds 51 min of work, 216 holds 68"),
    Known("falls", _LONG_SS, 3, 219, 219, "220 min holds 52 min of work, 219 holds 69"),
    Known("jumps", _LONG_SS, 0, 182, 182, "183 min holds 50 min of work, 182 holds 40"),
    Known("jumps", _LONG_SS, 0, 185, 185, "186 min holds 51 min of work, 185 holds 40"),
    Known("jumps", _LONG_SS, 0, 253, 253, "254 min holds 70 min of work, 253 holds 59"),
    Known("jumps", _LONG_SS, 0, 255, 255, "256 min holds 70 min of work, 255 holds 59"),
    Known("jumps", _LONG_SS, 0, 260, 260, "261 min holds 71 min of work, 260 holds 60"),
    Known("jumps", _LONG_SS, 2, 217, 217, "218 min holds 63 min of work, 217 holds 48"),
    Known("jumps", _LONG_SS, 2, 223, 223, "224 min holds 64 min of work, 223 holds 48"),
    Known("jumps", _LONG_SS, 3, 215, 215, "216 min holds 68 min of work, 215 holds 51"),
    Known("jumps", _LONG_SS, 3, 218, 218, "219 min holds 69 min of work, 218 holds 51"),
    Known("jumps", _LONG_SS, 3, 223, 223, "224 min holds 69 min of work, 223 holds 52"),
    Known("jumps", _LONG_SS, 4, 235, 235, "236 min is 3 blocks, 79 min; 235 is 2, 60"),
    Known("flip", _LONG_SS, 0, 183, 185, "2 and 3 blocks swap twice around 184 min"),
    Known("flip", _LONG_SS, 0, 254, 260, "3 and 4 blocks swap from minute to minute"),
    Known("flip", _LONG_SS, 1, 181, 185, "3 and 4 blocks swap from minute to minute"),
    Known("flip", _LONG_SS, 1, 232, 235, "4 and 5 blocks swap around 232 min"),
    Known("flip", _LONG_SS, 1, 282, 283, "5 and 6 blocks swap around 282 min"),
    Known("flip", _LONG_SS, 2, 218, 223, "2 and 3 blocks swap around 218 min"),
    Known("flip", _LONG_SS, 3, 216, 223, "2 and 3 blocks swap from minute to minute"),
    Known("booked", _OVER_UNDER, 0, 56.9, 56.9, "fixed reps: 57 min booked, 61 on the card"),
    Known("booked", _OVER_UNDER, 0, 79.9, 79.9, "fixed reps: 80 min booked, 85 on the card"),
    Known("booked", _SS, 1, 78.0, 78.0, "fixed reps: 78 min booked, 75 on the card"),
    Known("booked", _RUN_THRESHOLD, 1, 50.0, 50.0, "fixed reps: 50 min booked, 53 on the card"),
    Known("booked", _RUN_THRESHOLD, 2, 59.4, 59.4, "fixed reps: 59 min booked, 56 on the card"),
)
# fmt: on


class Card(NamedTuple):
    """A built card: its length, its minutes of work and its work blocks."""

    length: float
    work: float
    blocks: int


class Booking(NamedTuple):
    """A rotating session a plan on offer books."""

    plan: str
    key: ActivityKey
    number: int
    minutes: float


def _card(activity: ActivityDefinition, minutes: float) -> Card:
    """Build the card a booking of ``minutes`` gets and measure it."""
    tss = assignment_target_tss(activity, minutes / 60.0, None)
    segments = activity.segments(tss)
    if isinstance(activity, OverUnderActivity):
        work = segments[1][0] + segments[2][0]
    else:
        hardest = max(intensity for _, intensity in segments)
        work = sum(length for length, intensity in segments if intensity == hardest)
    steps = activity.build(tss).steps
    repeat = next((step for step in steps if step.type == "repeat"), None)
    blocks = (
        repeat.iterations
        if repeat is not None
        else sum(step.type not in ("warmup", "cooldown") for step in steps)
    )
    return Card(activity.duration_minutes_exact(tss), work, blocks)


def _set_card(key: ActivityKey, number: int, minutes: float) -> Card:
    return _card(with_set(get_activity(key), number), minutes)


@pytest.fixture(scope="module")
def swept() -> dict[tuple[ActivityKey, int], dict[int, Card]]:
    """Each set's cards, a whole minute apart, over the range that meets them."""
    out = {}
    for key, schemes in SET_SCHEMES.items():
        for number in range(len(schemes) + 1):
            cards = {m: _set_card(key, number, m) for m in range(10, 481)}
            met = [m for m, card in cards.items() if abs(card.length - m) <= 0.5]
            out[key, number] = {m: cards[m] for m in range(min(met), max(met) + 1)}
    return out


@pytest.fixture(scope="module")
def bookings() -> list[Booking]:
    """The rotating sessions of the plans on offer, each plan in date order."""
    out = []
    for name, scenario in SCENARIOS.items():
        if scenario.ambition not in BLUEPRINTS[scenario.goals[0].goal_type].offered:
            continue
        assignments = generate_plan(scenario.to_request()).assignments
        occurrences = set_occurrences(assignments)
        out.extend(
            Booking(
                name,
                a.activity_key,
                set_index(a.activity_key, occurrences[a.slot_id]),
                a.target_hours * 60.0,
            )
            for a in sorted(assignments, key=lambda a: (a.date, a.slot_id))
            if a.activity_key in SET_SCHEMES
        )
    return out


def _assert_only_known(
    rule: str, found: dict[tuple[ActivityKey, int, float], str]
) -> None:
    """Fail on a breach ``KNOWN`` does not list, and on a listed one that is gone."""
    rows = [row for row in KNOWN if row.rule == rule]
    slack = _BOOKED_MATCH if rule == "booked" else 0.0
    matched: dict[Known, set[float]] = defaultdict(set)
    new = []
    for (key, number, minute), what in found.items():
        row = next(
            (
                row
                for row in rows
                if (row.key, row.number) == (key, number)
                and row.first - slack <= minute <= row.last + slack
            ),
            None,
        )
        if row is None:
            new.append(f"{key.value} set {number} at {minute:.1f} min: {what}")
        else:
            matched[row].add(minute)
    assert not new, "\n".join(new)
    gone = [
        row
        for row in rows
        if len(matched[row]) < (1 if slack else row.last - row.first + 1)
    ]
    assert not gone, f"no longer occurs, remove from KNOWN: {gone}"


@pytest.mark.parametrize("rule", ["falls", "jumps"])
def test_one_more_booked_minute_moves_the_work_only_a_little(swept, rule: str) -> None:
    found = {}
    for (key, number), cards in swept.items():
        for minute in list(cards)[:-1]:
            before, after = cards[minute].work, cards[minute + 1].work
            gain = after - before
            broke = gain < -_WORK_FALL - 1e-6 if rule == "falls" else gain >= _WORK_JUMP
            if broke:
                found[key, number, minute] = f"work {before:.1f} -> {after:.1f}"
    _assert_only_known(rule, found)


def test_the_block_count_does_not_flip_at_a_loss_of_work(swept) -> None:
    found = {}
    for (key, number), cards in swept.items():
        if key in _SWIMS:
            continue
        runs = [list(run) for _, run in groupby(cards, lambda m, c=cards: c[m].blocks)]
        for left, odd, right in zip(runs, runs[1:], runs[2:], strict=False):
            if (
                len(odd) > _FLIP_MINUTES
                or cards[left[-1]].blocks != cards[right[0]].blocks
            ):
                continue
            losses = (
                cards[left[-1]].work - cards[odd[0]].work,
                cards[odd[-1]].work - cards[right[0]].work,
            )
            if max(losses) > _FLIP_LOSS:
                for minute in odd:
                    found[key, number, minute] = (
                        f"{cards[minute].blocks} blocks between runs of "
                        f"{cards[left[-1]].blocks}"
                    )
    _assert_only_known("flip", found)


def test_a_card_stays_near_its_booking_over_its_whole_range(swept) -> None:
    far = [
        (key.value, number, minute, round(card.length, 1))
        for (key, number), cards in swept.items()
        for minute, card in cards.items()
        if abs(card.length - minute) > _RANGE_MINUTES + 1e-6
    ]
    assert not far


def test_a_booked_card_is_about_as_long_as_its_booking(bookings) -> None:
    found = {}
    for booking in bookings:
        length = _set_card(booking.key, booking.number, booking.minutes).length
        if abs(length - booking.minutes) > _BOOKED_MINUTES:
            found[booking.key, booking.number, booking.minutes] = (
                f"{booking.plan}: card {length:.1f} min"
            )
    _assert_only_known("booked", found)


def test_the_long_sweet_spot_ride_never_loses_work_along_a_plan(bookings) -> None:
    last: dict[str, float] = {}
    lost = []
    for booking in bookings:
        if booking.key is not _LONG_SS:
            continue
        work = _set_card(booking.key, booking.number, booking.minutes).work
        if work < last.get(booking.plan, 0.0) - _WORK_FALL - 1e-6:
            lost.append((booking.plan, booking.number, round(work, 1)))
        last[booking.plan] = work
    assert last
    assert not lost


def test_a_session_trimmed_by_a_fifth_keeps_its_share_of_the_work(bookings) -> None:
    assert {booking.key for booking in bookings} == set(_TRIM_FLOORS)
    deep = []
    for booking in bookings:
        whole = _set_card(booking.key, booking.number, booking.minutes).work
        cut = _set_card(booking.key, booking.number, booking.minutes * _TRIM).work
        if cut / whole < _TRIM_FLOORS[booking.key] - 1e-9:
            deep.append(
                (booking.plan, booking.key.value, booking.number, round(cut / whole, 3))
            )
    assert not deep
