"""A card's fuel cue says what the brief sheet says for a session that long."""

from __future__ import annotations

import pytest

from endury.planner.activity import ensure_registry_loaded, get_activity
from endury.planner.activity.steps import (
    _FLUID_CUE,
    _carb_cue,
    session_coaching_notes,
)
from endury.planner.foundations.types import ActivityKey, GoalType
from endury.planning.brief.fuel import FUELLING, _during_band


@pytest.mark.parametrize("minutes", [100.0, 150.0, 170.0, 180.0, 240.0, 400.0])
def test_card_carbs_are_the_sheets_band(minutes: float) -> None:
    low, high = _during_band(minutes)["carbs_g_per_h"]
    assert _carb_cue(minutes).startswith(f"{low}-{high} g carbs / h")


def test_card_fluid_is_the_sheets_band() -> None:
    low, high = FUELLING["during"][1]["fluid_ml_per_h"]
    assert _FLUID_CUE.startswith(f"{low}-{high} ml fluid / h")


@pytest.mark.parametrize("run_minutes", [45.0, 80.0, 115.0])
def test_the_long_bricks_carbs_are_the_band_of_ride_and_run(run_minutes: float) -> None:
    """The run follows a ride of three hours or more, so its own length misleads."""
    ensure_registry_loaded()
    brick = get_activity(ActivityKey.RUN_BRICK_LONG)
    notes = session_coaching_notes(
        brick,
        brick.build(brick.tss_max),
        duration_min=run_minutes,
        resolver=None,
        goal=GoalType.IRONMAN,
    )
    low, high = _during_band(180.0 + run_minutes)["carbs_g_per_h"]
    (fuel,) = [n for n in notes if "carbs / h" in n]
    assert f"{low}-{high} g carbs / h" in fuel


@pytest.mark.parametrize("goal", [None, GoalType.HALF_IRONMAN])
def test_a_long_brick_outside_an_ironman_plan_fuels_by_its_own_length(
    goal: GoalType | None,
) -> None:
    """The ride before it is not known there, so no three hours are assumed."""
    ensure_registry_loaded()
    brick = get_activity(ActivityKey.RUN_BRICK_LONG)
    notes = session_coaching_notes(
        brick,
        brick.build(brick.tss_max),
        duration_min=80.0,
        resolver=None,
        goal=goal,
    )
    low, high = _during_band(80.0)["carbs_g_per_h"]
    (fuel,) = [n for n in notes if "carbs / h" in n]
    assert f"{low}-{high} g carbs / h" in fuel
