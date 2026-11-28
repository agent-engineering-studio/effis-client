"""Are the numbers of a text in the facts it was written from?

The rule of every text made from this library: the numbers come from the
data, a model may explain them, never invent them. :func:`check_text` is the
check a text goes through before anyone reads it, whoever wrote it.

It asks whether each number of the text is somewhere in the facts. It does
not ask whether it is said of the right thing: "160 ha burnt in 2020" passes
if 160 is the figure of 2023. The faithfulness set (``benchmarks/``) measures
that; this refuses the invented number, which is the common fault.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

_NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:st|nd|rd|th)?(?!\w)"
)
_DIGITS = re.compile(r"\d+(?:\.\d+)?")


def numbers(text: str) -> list[str]:
    """The numbers of a text, as written and in order.

    ``3,455`` is one number (a comma between groups of three digits is a
    thousands separator), ``90th`` is 90, ``2026-11-28`` is three numbers,
    and digits inside a word (``mf010``) are not a number.
    """
    return _NUMBER.findall(text)


def check_text(text: str, facts: dict[str, Any]) -> list[str]:
    """The numbers of ``text`` that are not in ``facts``, as written (empty: all found).

    A number of the text is found when a figure of the facts, rounded to the
    decimals the text uses, is that number: ``129`` and ``129.0`` both match
    129.04, ``130`` does not. Dates count by their parts (``23 August 2020``
    matches ``2020-08-23``). A zero is found only when a fact is exactly
    zero: 0.368 does not make "0 ha" true, and "not available" is never zero.
    """
    known = set(_figures(facts))
    return [token for token in numbers(text) if not any(_same(token, v) for v in known)]


def _same(token: str, fact: float) -> bool:
    plain = token.replace(",", "")
    decimals = len(plain.partition(".")[2])
    if float(plain) == 0:
        return fact == 0
    return round(fact, decimals) == float(plain)


def _figures(value: Any) -> Iterator[float]:
    """Every number in a tree of facts: values, keys, and the digits inside strings."""
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        yield abs(float(value))
    elif isinstance(value, str):
        yield from (float(d) for d in _DIGITS.findall(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _figures(key)
            yield from _figures(item)
    else:
        for item in value:
            yield from _figures(item)
