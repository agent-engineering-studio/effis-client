"""The official EFFIS fire danger classes of the Fire Weather Index.

EFFIS maps the FWI in six classes with fixed thresholds, the same over all
of Europe and in every season. The thresholds are the ones of its technical
background page (``about-effis/technical-background/fire-danger-forecast``,
read 2026-11-28):

=============  ============
class          FWI
=============  ============
Low            below 11.2
Moderate       11.2 - 21.3
High           21.3 - 38.0
Very High      38.0 - 50.0
Extreme        50.0 - 70.0
Very Extreme   above 70.0
=============  ============

The page does not say which class a value exactly on a boundary belongs to:
here it belongs to the higher one (21.3 is High), the cautious reading.

These are EFFIS's classes, not a risk for a place: they say nothing of what
can burn there. A monitor that weighs fuel and slope has its own bands.
"""

from __future__ import annotations

import math
from typing import Literal

DangerClass = Literal["Low", "Moderate", "High", "Very High", "Extreme", "Very Extreme"]

#: Each class with the FWI it starts at, lowest first.
DANGER_CLASSES: tuple[tuple[DangerClass, float], ...] = (
    ("Low", 0.0),
    ("Moderate", 11.2),
    ("High", 21.3),
    ("Very High", 38.0),
    ("Extreme", 50.0),
    ("Very Extreme", 70.0),
)


def danger_class(fwi: float) -> DangerClass:
    """The official EFFIS danger class of an FWI value.

    Raises ``ValueError`` for a negative or non-finite value: the index
    starts at zero, and a missing value is not a low one.
    """
    if not math.isfinite(fwi) or fwi < 0:
        raise ValueError(f"not an FWI value: {fwi!r}")
    name: DangerClass = "Low"
    for candidate, starts_at in DANGER_CLASSES:
        if fwi >= starts_at:
            name = candidate
    return name
