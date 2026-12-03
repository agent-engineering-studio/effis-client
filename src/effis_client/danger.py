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

Since 0.5.0 the table lives once in :mod:`limen_common.danger`, with lower
case labels ("very high"): :data:`EFFIS_FWI_CLASSES` and :func:`effis_class`
are re-exported here and are what :class:`effis_client.Facts` writes. The
title-case names below (:func:`danger_class`, :data:`DANGER_CLASSES`,
:data:`DangerClass`) are kept as thin aliases for one minor release and warn
when called; they will go in 0.6.0.

These are EFFIS's classes, not a risk for a place: they say nothing of what
can burn there. A monitor that weighs fuel and slope has its own bands.
"""

from __future__ import annotations

import warnings
from typing import Literal

from limen_common.danger import EFFIS_FWI_CLASSES, effis_class

DangerClass = Literal["Low", "Moderate", "High", "Very High", "Extreme", "Very Extreme"]

_TITLE: dict[str, DangerClass] = {
    "low": "Low",
    "moderate": "Moderate",
    "high": "High",
    "very high": "Very High",
    "extreme": "Extreme",
    "very extreme": "Very Extreme",
}

#: Each class with the FWI it starts at, lowest first. Deprecated: read
#: :data:`EFFIS_FWI_CLASSES` (start first, lower-case label).
DANGER_CLASSES: tuple[tuple[DangerClass, float], ...] = tuple(
    (_TITLE[label], starts_at) for starts_at, label in EFFIS_FWI_CLASSES
)


def danger_class(fwi: float) -> DangerClass:
    """The official EFFIS danger class of an FWI value, in title case.

    Deprecated since 0.5.0: use :func:`effis_class`, which says
    ``"very high"`` and answers ``None`` for a value that was not measured.

    Raises ``ValueError`` for a negative or non-finite value: the index
    starts at zero, and a missing value is not a low one.
    """
    warnings.warn(
        "danger_class is deprecated: use effis_class (lower-case labels, from limen-common)",
        DeprecationWarning,
        stacklevel=2,
    )
    label = effis_class(fwi)
    assert label is not None  # fwi is a float here, never None
    return _TITLE[label]


__all__ = ["DANGER_CLASSES", "EFFIS_FWI_CLASSES", "DangerClass", "danger_class", "effis_class"]
