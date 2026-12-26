"""Tests for the deterministic "why this session" composer (sessions/why)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from types import MappingProxyType

import pytest

from endury.planner.activity import ensure_registry_loaded
from endury.planner.foundations.types import (
    ActivityAssignment,
    ActivityKey,
    GoalType,
    PhasePlan,
    PhaseType,
    PlacedSession,
    RaceGoal,
    SessionOrigin,
    SportType,
    WeekMode,
    WeekSpec,
)
from endury.planner.pipeline import PlanResult
from endury.planner.sessions import why as mod
from endury.planner.sessions.menus.types import (
    PhaseMenu,
    PlanBlueprint,
    Progression,
    Rationale,
    Slot,
    Variant,
    Weekday,
)

ensure_registry_loaded()

GOAL = GoalType.RUNNING_MARATHON
#: Plan week 0 opens on this Monday; every fixture date derives from it.
MONDAY = date(2026, 3, 2)


def _week(
    index: int,
    *,
    phase: PhaseType = PhaseType.BUILD,
    mode: WeekMode = WeekMode.LOAD,
    owning_goal: RaceGoal | None = None,
) -> WeekSpec:
    return WeekSpec(
        week=index,
        phase=phase,
        mode=mode,
        sport_split={SportType.RUNNING: 1.0},
        effective_goal=GOAL,
        owning_goal=owning_goal,
    )


def _placed(
    slot_id: str,
    week: int,
    *,
    key: ActivityKey = ActivityKey.RUN_LONG,
    sport: SportType = SportType.RUNNING,
    slot_name: str | None = "long_run",
    origin: SessionOrigin = SessionOrigin.ANCHOR,
) -> PlacedSession:
    return PlacedSession(
        slot_id=slot_id,
        activity_key=key,
        sport=sport,
        origin=origin,
        week=week,
        day_of_week=6,
        target_hours=1.0,
        slot_name=slot_name,
    )


def _result(
    weeks: list[WeekSpec],
    sessions: list[PlacedSession],
    *,
    keys: dict[str, ActivityKey] | None = None,
    prior: tuple[WeekSpec, ...] = (),
) -> PlanResult:
    keys = keys or {}
    assignments = [
        ActivityAssignment(
            slot_id=s.slot_id,
            date=date.fromordinal(MONDAY.toordinal() + 7 * s.week + 6),
            activity_key=keys.get(s.slot_id, s.activity_key),
            target_hours=s.target_hours,
        )
        for s in sessions
    ]
    return PlanResult(
        phase_plan=PhasePlan(
            weeks=weeks,
            race_events=[],
            a_goal=RaceGoal(goal_type=GOAL, race_date=date(2026, 6, 7), priority="A"),
            prior_weeks=prior,
        ),
        sessions=sessions,
        assignments=assignments,
    )


def _blueprint(*slots: Slot, mode_key: str = "load") -> PlanBlueprint:
    return PlanBlueprint(
        goal=GOAL,
        phases=MappingProxyType(
            {
                (phase, mode_key): PhaseMenu(
                    phase=phase, mode_key=mode_key, slots=slots
                )
                for phase in (PhaseType.BASE, PhaseType.BUILD)
            }
        ),
    )


@pytest.fixture
def menu(monkeypatch) -> callable:
    """Install a synthetic BLUEPRINTS registry for the composer to read."""

    def install(*slots: Slot, mode_key: str = "load") -> None:
        monkeypatch.setattr(
            mod, "BLUEPRINTS", {GOAL: _blueprint(*slots, mode_key=mode_key)}
        )

    return install


class TestAuthoredWhy:
    def test_variant_rationale_wins_over_the_slot(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Variant why."),
                    ),
                ),
                rationale=Rationale(athlete_why="Slot why."),
            )
        )
        result = _result([_week(0)], [_placed("s0", 0)])
        assert mod.compose_why_details(result)["s0"][0] == "Variant why."

    def test_slot_rationale_fills_in_for_a_variant_without_one(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(intent="dev-only"),
                    ),
                ),
                rationale=Rationale(athlete_why="Slot why."),
            )
        )
        result = _result([_week(0)], [_placed("s0", 0)])
        assert mod.compose_why_details(result)["s0"][0] == "Slot why."

    def test_a_rotated_key_still_matches_its_variant(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rotation=(
                            ActivityKey.RUN_LONG,
                            ActivityKey.RUN_LONG_PROGRESSION,
                        ),
                        rationale=Rationale(athlete_why="Rotated why."),
                    ),
                ),
            )
        )
        result = _result(
            [_week(0)],
            [_placed("s0", 0)],
            keys={"s0": ActivityKey.RUN_LONG_PROGRESSION},
        )
        assert mod.compose_why_details(result)["s0"][0] == "Rotated why."

    def test_an_unauthored_slot_falls_back_to_the_family_sentence(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(activity_key=ActivityKey.RUN_LONG, bounds=(60, 120)),
                ),
            )
        )
        result = _result([_week(0)], [_placed("s0", 0)])
        assert (
            mod.compose_why_details(result)["s0"][0]
            == mod.FAMILY_WHY[mod.ActivityFamily.LONG]
        )

    def test_a_slot_eased_after_a_tune_up_race_says_so(self, menu) -> None:
        # R-SESS-031: the generator books an easy run in a threshold slot; the
        # slot's own why describes the hard session it replaced.
        menu(
            Slot(
                name="tue_threshold",
                day=Weekday.TUE,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_THRESHOLD,
                        bounds=(45, 60),
                        rationale=Rationale(athlete_why="Never rendered."),
                    ),
                ),
            )
        )
        placed = _placed("s0", 0, key=ActivityKey.RUN_EASY, slot_name="tue_threshold")
        result = _result([_week(0)], [placed])
        assert mod.compose_why_details(result)["s0"][0] == mod.EASED_AFTER_RACE_WHY

    def _test_why(self, menu, *variants: Variant, slot_name: str | None) -> str:
        menu(Slot(name="long_run", day=Weekday.SUN, variants=variants))
        placed = _placed(
            "s0",
            0,
            key=ActivityKey.RUN_THRESHOLD_TEST,
            slot_name=slot_name,
            origin=SessionOrigin.TEST,
        )
        return mod.compose_why_details(_result([_week(0)], [placed]))["s0"][0]

    def test_a_menu_test_reads_its_slots_why(self, menu) -> None:
        test = Variant(
            activity_key=ActivityKey.RUN_THRESHOLD_TEST,
            bounds=(30, 60),
            rationale=Rationale(athlete_why="Test why."),
        )
        assert self._test_why(menu, test, slot_name="long_run") == "Test why."

    def test_an_injected_test_keeps_the_family_sentence(self, menu) -> None:
        test = Variant(
            activity_key=ActivityKey.RUN_THRESHOLD_TEST,
            bounds=(30, 60),
            rationale=Rationale(athlete_why="Never rendered."),
        )
        assert (
            self._test_why(menu, test, slot_name=None)
            == mod.FAMILY_WHY[mod.ActivityFamily.TEST]
        )

    @pytest.mark.parametrize(
        "rotation",
        [
            pytest.param(
                (ActivityKey.RUN_LONG, ActivityKey.RUN_THRESHOLD_TEST), id="rotated"
            ),
            pytest.param((), id="booked-in-another-slot"),
        ],
    )
    def test_a_test_in_another_sessions_place_keeps_the_family_sentence(
        self, menu, rotation: tuple[ActivityKey, ...]
    ) -> None:
        # The slot's why describes the session the test replaces, and the test
        # is no session eased after a race.
        long_run = Variant(
            activity_key=ActivityKey.RUN_LONG,
            bounds=(60, 120),
            rotation=rotation,
            rationale=Rationale(athlete_why="Never rendered."),
        )
        assert (
            self._test_why(menu, long_run, slot_name="long_run")
            == mod.FAMILY_WHY[mod.ActivityFamily.TEST]
        )

    def test_a_non_menu_session_has_no_slot_provenance(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Never rendered."),
                    ),
                ),
            )
        )
        result = _result([_week(0)], [_placed("s0", 0, slot_name=None)])
        assert "Never rendered." not in mod.compose_why_details(result)["s0"][0]

    def test_a_goal_with_no_blueprint_falls_back(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "BLUEPRINTS", {})
        result = _result([_week(0)], [_placed("s0", 0)])
        assert (
            mod.compose_why_details(result)["s0"][0]
            == mod.FAMILY_WHY[mod.ActivityFamily.LONG]
        )

    def test_a_phase_mode_the_blueprint_does_not_cover_falls_back(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Never rendered."),
                    ),
                ),
            ),
            mode_key="taper",
        )
        result = _result([_week(0)], [_placed("s0", 0)])
        assert "Never rendered." not in mod.compose_why_details(result)["s0"][0]

    def test_an_unknown_slot_name_falls_back(self, menu) -> None:
        menu(
            Slot(
                name="other_slot",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Never rendered."),
                    ),
                ),
            )
        )
        result = _result([_week(0)], [_placed("s0", 0)])
        assert "Never rendered." not in mod.compose_why_details(result)["s0"][0]

    def test_a_race_week_without_a_race_menu_reads_the_recovery_menu(
        self, menu
    ) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Recovery-menu why."),
                    ),
                ),
            ),
            mode_key="recovery",
        )
        result = _result(
            [_week(0, mode=WeekMode.RACE)],
            [_placed("s0", 0)],
        )
        assert mod.compose_why_details(result)["s0"][0] == "Recovery-menu why."

    def test_a_race_week_with_a_race_menu_reads_it(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Race-menu why."),
                    ),
                ),
            ),
            mode_key="race",
        )
        result = _result([_week(0, mode=WeekMode.RACE)], [_placed("s0", 0)])
        assert mod.compose_why_details(result)["s0"][0] == "Race-menu why."

    def test_a_taper_week_reads_the_taper_menu(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rationale=Rationale(athlete_why="Taper-menu why."),
                    ),
                ),
            ),
            mode_key="taper",
        )
        result = _result([_week(0, mode=WeekMode.TAPER)], [_placed("s0", 0)])
        assert mod.compose_why_details(result)["s0"][0] == "Taper-menu why."


class TestProgressionPosition:
    def _menu_with_progression(self, menu, name: str = "long_run_ramp") -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        progression=Progression(name=name),
                    ),
                    Variant(
                        activity_key=ActivityKey.RUN_LONG_PROGRESSION,
                        bounds=(60, 120),
                        progression=Progression(name=name),
                    ),
                ),
            )
        )

    def _positions(self, result: PlanResult) -> dict[str, str | None]:
        """Return each session's position sentence, ``None`` without one."""
        return {
            slot_id: next((p for p in why if p.startswith("Session ")), None)
            for slot_id, why in mod.compose_why_details(result).items()
        }

    def test_a_group_of_one_gets_no_position_paragraph(self, menu) -> None:
        self._menu_with_progression(menu)
        result = _result([_week(0)], [_placed("s0", 0)])
        assert len(mod.compose_why_details(result)["s0"]) == 2

    def test_a_shared_progression_groups_across_activity_keys(self, menu) -> None:
        self._menu_with_progression(menu)
        result = _result(
            [_week(0), _week(1)],
            [_placed("s0", 0), _placed("s1", 1)],
            keys={"s1": ActivityKey.RUN_LONG_PROGRESSION},
        )
        assert self._positions(result) == {
            "s0": "Session 1 of 2 of this kind in this phase.",
            "s1": "Session 2 of 2 of this kind in this phase.",
        }

    def test_each_phase_counts_its_own_sessions(self, menu) -> None:
        self._menu_with_progression(menu)
        weeks = [_week(0, phase=PhaseType.BASE), _week(1), _week(2)]
        result = _result(weeks, [_placed(f"s{w}", w) for w in range(3)])
        assert self._positions(result) == {
            "s0": None,
            "s1": "Session 1 of 2 of this kind in this phase.",
            "s2": "Session 2 of 2 of this kind in this phase.",
        }

    @pytest.mark.parametrize("mode", [WeekMode.RECOVERY, WeekMode.RACE_RECOVERY])
    def test_a_recovery_week_is_not_counted_with_the_load_weeks(
        self, menu, mode: WeekMode
    ) -> None:
        self._menu_with_progression(menu)
        weeks = [_week(0), _week(1, mode=mode), _week(2)]
        result = _result(weeks, [_placed(f"s{w}", w) for w in range(3)])
        assert self._positions(result) == {
            "s0": "Session 1 of 2 of this kind in this phase.",
            "s1": None,
            "s2": "Session 2 of 2 of this kind in this phase.",
        }

    def test_a_tune_up_race_week_is_not_counted_with_the_final_taper(
        self, menu
    ) -> None:
        # A B race over the A race's own distance draws the same race-week menu,
        # weeks before the taper.
        self._menu_with_progression(menu)
        tune_up = RaceGoal(goal_type=GOAL, race_date=date(2026, 3, 8), priority="B")
        weeks = [
            _week(0, phase=PhaseType.TAPER, mode=WeekMode.RACE, owning_goal=tune_up),
            _week(1),
            _week(2, phase=PhaseType.TAPER, mode=WeekMode.RACE),
        ]
        result = _result(weeks, [_placed("s0", 0), _placed("s2", 2)])
        assert self._positions(result) == {"s0": None, "s2": None}

    def test_sessions_without_a_progression_group_on_slot_and_key(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        rotation=(
                            ActivityKey.RUN_LONG,
                            ActivityKey.RUN_LONG_PROGRESSION,
                        ),
                    ),
                ),
            )
        )
        result = _result(
            [_week(0), _week(1), _week(2)],
            [
                _placed("s0", 0),
                _placed("s1", 1, key=ActivityKey.RUN_LONG_PROGRESSION),
                _placed("s2", 2),
            ],
        )
        assert self._positions(result) == {
            "s0": "Session 1 of 2 of this kind in this phase.",
            "s1": None,
            "s2": "Session 2 of 2 of this kind in this phase.",
        }

    def test_a_replan_says_what_is_left_of_the_phase_it_resumes(self, menu) -> None:
        self._menu_with_progression(menu)
        weeks = [_week(0, phase=PhaseType.BASE), _week(1, phase=PhaseType.BASE)]
        weeks += [_week(2), _week(3)]
        result = _result(
            weeks,
            [_placed(f"s{w}", w) for w in range(4)],
            prior=(_week(-1, phase=PhaseType.BASE),),
        )
        assert self._positions(result) == {
            "s0": "Session 1 of 2 of this kind left in this phase.",
            "s1": "Session 2 of 2 of this kind left in this phase.",
            # The build lies wholly ahead, so its count is complete.
            "s2": "Session 1 of 2 of this kind in this phase.",
            "s3": "Session 2 of 2 of this kind in this phase.",
        }

    def test_sessions_before_the_first_day_are_not_counted(self, menu) -> None:
        self._menu_with_progression(menu)
        result = _result(
            [_week(0), _week(1), _week(2)],
            [_placed(f"s{w}", w) for w in range(3)],
            prior=(_week(-1),),
        )
        why = mod.compose_why_details(result, MONDAY + timedelta(weeks=1))
        assert "Session 1 of 2 of this kind left in this phase." in why["s1"]
        assert "Session 2 of 2 of this kind left in this phase." in why["s2"]

    def test_a_phase_opened_in_the_resumed_week_counts_what_is_left(self, menu) -> None:
        self._menu_with_progression(menu)
        result = _result(
            [_week(0), _week(1), _week(2)], [_placed(f"s{w}", w) for w in range(3)]
        )
        why = mod.compose_why_details(result, MONDAY + timedelta(weeks=1))
        assert "Session 1 of 2 of this kind left in this phase." in why["s1"]
        assert "Session 2 of 2 of this kind left in this phase." in why["s2"]


class TestPhaseParagraph:
    def _sentence(
        self,
        weeks: list[WeekSpec],
        week_index: int,
        *,
        origin: SessionOrigin = SessionOrigin.ANCHOR,
        prior: tuple[WeekSpec, ...] = (),
    ) -> str:
        placed = _placed("s0", week_index, slot_name=None, origin=origin)
        result = _result(weeks, [placed], prior=prior)
        return mod.compose_why_details(result)["s0"][-1]

    def test_a_load_week_names_the_next_recovery_week(self) -> None:
        weeks = [_week(0), _week(1), _week(2, mode=WeekMode.RECOVERY)]
        assert self._sentence(weeks, 0) == (
            "Build week 1 of 3. Next recovery week starts Mar 16."
        )

    def test_a_load_week_with_no_recovery_ahead_says_only_the_number(self) -> None:
        assert self._sentence([_week(0), _week(1)], 1) == "Build week 2 of 2."

    @pytest.mark.parametrize(
        ("phase", "name"), [(PhaseType.BASE, "Base"), (PhaseType.PEAK, "Peak")]
    )
    def test_a_load_week_names_its_own_phase(self, phase: PhaseType, name: str) -> None:
        weeks = [_week(0, phase=phase), _week(1, mode=WeekMode.RECOVERY)]
        assert self._sentence(weeks, 0) == (
            f"{name} week 1 of 2. Next recovery week starts Mar 9."
        )

    def test_a_replan_counts_on_from_the_weeks_already_trained(self) -> None:
        weeks = [_week(0), _week(1, mode=WeekMode.RECOVERY)]
        prior = tuple(_week(w, phase=PhaseType.BASE) for w in (-3, -2, -1))
        assert self._sentence(weeks, 0, prior=prior) == (
            "Build week 4 of 5. Next recovery week starts Mar 9."
        )
        assert self._sentence(weeks, 1, prior=prior).startswith("Recovery week 5 of 5")

    def test_a_recovery_week(self) -> None:
        weeks = [_week(0), _week(1, mode=WeekMode.RECOVERY)]
        assert self._sentence(weeks, 1).startswith("Recovery week 2 of 2 — absorb")

    def test_a_test_in_a_recovery_week_is_not_told_to_hold_back(self) -> None:
        weeks = [_week(0), _week(1, mode=WeekMode.RECOVERY)]
        assert self._sentence(weeks, 1, origin=SessionOrigin.TEST) == (
            "Recovery week 2 of 2 — tests get your full effort, everything else "
            "stays easy."
        )

    def test_a_taper_week(self) -> None:
        weeks = [_week(0), _week(1, phase=PhaseType.TAPER, mode=WeekMode.TAPER)]
        assert self._sentence(weeks, 1).startswith("Taper week 2 of 2 —")

    def test_a_race_week(self) -> None:
        weeks = [_week(0), _week(1, phase=PhaseType.TAPER, mode=WeekMode.RACE)]
        assert self._sentence(weeks, 1).startswith("Race week 2 of 2 —")

    def test_a_post_race_recovery_week(self) -> None:
        weeks = [_week(0), _week(1, mode=WeekMode.RACE_RECOVERY)]
        assert self._sentence(weeks, 1).startswith(
            "Recovery week 2 of 2, straight after a race —"
        )

    def test_a_maintenance_week_overrides_its_mode(self) -> None:
        weeks = [_week(0, phase=PhaseType.MAINTAIN)]
        # It never denies a race: the athlete may hold one inside the block.
        assert (
            self._sentence(weeks, 0)
            == "Maintenance week 1 of 1 — holding the fitness you have."
        )


class TestShape:
    def test_a_plan_with_no_assignments_composes_nothing(self) -> None:
        assert mod.compose_why_details(_result([_week(0)], [])) == {}

    def test_every_session_gets_at_most_three_paragraphs(self, menu) -> None:
        menu(
            Slot(
                name="long_run",
                day=Weekday.SUN,
                variants=(
                    Variant(
                        activity_key=ActivityKey.RUN_LONG,
                        bounds=(60, 120),
                        progression=Progression(name="ramp"),
                        rationale=Rationale(athlete_why="Authored."),
                    ),
                ),
            )
        )
        weeks = [_week(0), _week(1), _week(2, mode=WeekMode.RECOVERY)]
        result = _result(weeks, [_placed("s0", 0), _placed("s1", 1)])
        assert mod.compose_why_details(result)["s0"] == [
            "Authored.",
            "Session 1 of 2 of this kind in this phase.",
            "Build week 1 of 3. Next recovery week starts Mar 16.",
        ]

    def test_an_optional_session_opens_with_its_note(self) -> None:
        placed = replace(
            _placed("s0", 0, slot_name=None), optional_reason="Skip it if tired."
        )
        assert mod.compose_why_details(_result([_week(0)], [placed]))["s0"] == [
            "Skip it if tired.",
            mod.FAMILY_WHY[mod.ActivityFamily.LONG],
            "Build week 1 of 1.",
        ]
