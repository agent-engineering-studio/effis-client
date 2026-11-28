"""The official EFFIS danger classes, and the days the forecast reaches."""

from __future__ import annotations

from datetime import date

import pytest

from effis_client import DANGER_CLASSES, OUTLOOK_DAYS, danger_class, outlook_days


@pytest.mark.parametrize(
    ("fwi", "expected"),
    [
        (0.0, "Low"),
        (11.19, "Low"),
        (11.2, "Moderate"),
        (21.29, "Moderate"),
        (21.3, "High"),
        (37.9, "High"),
        (38.0, "Very High"),
        (50.0, "Extreme"),
        (69.9, "Extreme"),
        (70.0, "Very Extreme"),
        (140.0, "Very Extreme"),
    ],
)
def test_the_classes_are_the_ones_effis_publishes(fwi: float, expected: str) -> None:
    """A value on a boundary belongs to the higher class."""
    assert danger_class(fwi) == expected


def test_the_classes_go_up() -> None:
    starts = [starts_at for _, starts_at in DANGER_CLASSES]
    assert starts == sorted(starts)
    assert DANGER_CLASSES[0] == ("Low", 0.0)
    assert len(DANGER_CLASSES) == 6


@pytest.mark.parametrize("fwi", [-0.1, float("nan"), float("inf")])
def test_a_missing_value_is_not_a_low_one(fwi: float) -> None:
    with pytest.raises(ValueError, match="not an FWI value"):
        danger_class(fwi)


def test_the_outlook_is_today_and_the_next_two_days() -> None:
    assert OUTLOOK_DAYS == 2
    assert outlook_days(date(2026, 12, 30)) == (
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 1),
    )
