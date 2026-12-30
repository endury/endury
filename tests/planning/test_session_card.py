"""One function builds every stored session."""

from __future__ import annotations

from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "endury"


def test_only_the_card_builder_serializes_a_session() -> None:
    """A second place that builds a stored session drifts from the first.

    The plan builder, the week trim, the swap and the extra session each
    serialized their own until 2026-12-31: a new field had to be added in
    four places, and the trim's copy dropped the sentence that says a swapped
    or added session is there on request.
    """
    callers = sorted(
        path.relative_to(APP).as_posix()
        for path in APP.rglob("*.py")
        if "serialize_planned_session(" in path.read_text()
    )
    assert callers == ["planning/session_card.py", "planning/wire/sessions.py"]
