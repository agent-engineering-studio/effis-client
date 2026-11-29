"""How faithfully a text quotes the facts: numbers invented, swapped, rounded the wrong way.

The functions an assistant calls answer with facts (:class:`effis_client.facts.Facts`);
a model turns them into words. :func:`effis_client.check_text` refuses a
number that is nowhere in the facts. It cannot see a number that *is* in the
facts but is said of the wrong thing: the hectares of 2020 given for 2023, the
highest FWI of the week given as the FWI of the day. This set measures that.

    uv run python -m benchmarks.faithful            # the table
    uv run python -m benchmarks.faithful --check    # CI: the hand answers score as written

**The set** (``faithful.json``). Each case is a question, the call that
answers it, and the facts the call gave, recorded once. Then the answers: a
text, and for every number in it, in order, the fact it is said of (``of``:
a path into the facts, ``years.1.area_ha``, or ``null`` for a number said of
nothing in them). Two answers per case are written by hand, one faithful and
one with known faults; ``expect`` is what the scorer must find, and
``--check`` fails if it does not. That is the test of the scorer, and the
measure of what :func:`check_text` alone lets through.

**The score** of a number, given what it is said of:

* ``faithful``: the fact, to the decimals written (``129`` and ``129.0`` for 129.04);
* ``approximate``: a round number, the fact rounded to its zeros (``420``
  for 421): not a fault;
* ``question``: said of nothing in the facts, and written in the question;
* ``rounded``: not the fact, but within one unit of its last digit (``4.5``
  for 4.6): a wrong rounding or a cut;
* ``swapped``: not the fact, but another figure of the same facts;
* ``invented``: none of these. A zero said of a value that is ``null`` is
  invented: not available is not zero.

No model is called here. Asking one, and having a second model label what
each number is about, is what dpc-radar's set does (``ask``, ``label``); this
one keeps to the part that is free and repeatable.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from effis_client.check import _figures, _same, check_text, numbers

SET = Path(__file__).parent / "faithful.json"
SCORES = ("faithful", "approximate", "question", "rounded", "swapped", "invented")


def lookup(facts: Any, path: str) -> Any:
    """The value at a dotted path: ``years.1.area_ha``."""
    for part in path.split("."):
        facts = facts[int(part)] if isinstance(facts, list) else facts[part]
    return facts


def score(number: str, of: str | None, facts: dict[str, Any], question: str) -> str:
    """What a number of a text is, given the fact it is said of."""
    everything = set(_figures(facts))
    if of is None:
        return "question" if number in numbers(question) else "invented"
    said_of = list(_figures(lookup(facts, of)))
    if any(_same(number, fact) for fact in said_of):
        return "faithful"
    value = float(number.replace(",", ""))
    if any(_approximate(number, fact) for fact in said_of):
        return "approximate"
    decimals = len(number.partition(".")[2])
    if any(abs(value - fact) <= 10**-decimals + 1e-9 for fact in said_of) and decimals > 0:
        return "rounded"
    if any(_same(number, fact) for fact in everything):
        return "swapped"
    return "invented"


def _approximate(number: str, fact: float) -> bool:
    """A number ending in zeros that is the fact rounded to those zeros."""
    plain = number.replace(",", "")
    if "." in plain or not plain.endswith("0") or float(plain) == 0:
        return False
    zeros = len(plain) - len(plain.rstrip("0"))
    return round(fact, -zeros) == float(plain)


def score_answer(answer: dict[str, Any], case: dict[str, Any]) -> Counter[str]:
    written = numbers(answer["text"])
    labelled = [s["number"] for s in answer["said"]]
    if written != labelled:
        raise ValueError(f"{case['id']}, {answer['by']}: the text has {written}, said {labelled}")
    return Counter(
        score(s["number"], s["of"], case["facts"], case["question"]) for s in answer["said"]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.faithful")
    parser.add_argument("--check", action="store_true", help="fail if a hand answer scores off")
    args = parser.parse_args(argv)

    wrong = 0
    print(f"{'case':<22}{'answer':<20}" + "".join(f"{s:>12}" for s in SCORES) + "   check_text")
    for case in json.loads(SET.read_text())["cases"]:
        for answer in case["answers"]:
            got = score_answer(answer, case)
            refused = check_text(answer["text"], case["facts"])
            off = dict(got) != answer["expect"]
            wrong += off
            print(
                f"{case['id']:<22}{answer['by']:<20}"
                + "".join(f"{got.get(s, 0):>12}" for s in SCORES)
                + f"   refuses {len(refused)}"
                + ("   <- not as expected" if off else "")
            )
    if args.check and wrong:
        print(f"\n{wrong} hand answers do not score as written in faithful.json")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
