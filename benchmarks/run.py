"""Run the methods on the known cases and print how they score.

    uv run python -m benchmarks.run               # every method
    uv run python -m benchmarks.run --markdown    # the table of the documentation
    uv run python -m benchmarks.run --check       # CI: as in results.json
    uv run python -m benchmarks.run --record      # save today's outcomes

``--check`` fails when an outcome changes, so a changed case or a change in
the library is always a visible decision, never an accident. No network: the
cases read answers of the server saved under ``tests/fixtures/``.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

from benchmarks.methods import METHODS, Method

HERE = Path(__file__).parent
FIXTURES = HERE.parent / "tests" / "fixtures"
RESULTS = HERE / "results.json"
MARK = {"pass": "✅", "fail": "❌"}


def load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = tomllib.loads((HERE / "cases.toml").read_text())["case"]
    return cases


def label(check: dict[str, Any]) -> str:
    kind = check["kind"]
    if kind == "fwi":
        if "expect" in check:
            return f"the FWI at {check['point']} is {check['expect']}"
        return f"the FWI at {check['point']} is in [{check['min']}, {check['max']}]"
    if kind == "class":
        return f"the danger class at {check['point']} is {check['expect']}"
    if kind == "window":
        return f"{check['expect']} perimeters from {check['start']} to {check['end']}"
    if kind == "year":
        return f"{check['year']}: {check['fires']} fires, {check['area_ha']} ha"
    if kind == "absent":
        return f"{check['year']} is absent, not zero"
    return "an answer that is not data raises"


def answer(method: Method, case: dict[str, Any], check: dict[str, Any]) -> tuple[str, str]:
    """The outcome of one check, and what the method said."""
    body = (FIXTURES / case["fixture"]).read_bytes()[: case.get("truncate")]
    kind = check["kind"]
    try:
        if kind in ("fwi", "class"):
            value = method.fwi(case.get("content_type", "image/tiff"), body, tuple(check["point"]))
            if kind == "class":
                import effis_client

                got = None if value is None else effis_client.danger_class(value)
                return _mark(got == check["expect"]), str(got)
            if "expect" in check:
                return _mark(check["expect"] == "none" and value is None), _said(value)
            ok = value is not None and check["min"] <= value <= check["max"]
            return _mark(ok), _said(value)
        if kind == "window":
            kept = method.window(body, check["start"], check["end"])
            return _mark(kept == check["expect"]), str(kept)
        if kind in ("year", "absent"):
            years = method.years(body, case["municipality"])
            if kind == "absent":
                return _mark(check["year"] not in years), str(years.get(check["year"], "absent"))
            got_year = years.get(check["year"])
            return _mark(got_year == (check["fires"], check["area_ha"])), str(got_year)
        method.parse(body)
    except Exception as exc:
        raised = check.get("expect") in ("error", True)
        return _mark(raised), type(exc).__name__
    return "fail", "no error"


def _mark(ok: bool) -> str:
    return "pass" if ok else "fail"


def _said(value: float | None) -> str:
    return "none" if value is None else f"{value:.2f}"


def run(method: Method) -> list[tuple[str, str, str]]:
    """(key, outcome, what the method said) for every check of every case."""
    return [
        (f"{case['id']} · {label(check)}", *answer(method, case, check))
        for case in load_cases()
        for check in case["check"]
    ]


def markdown(results: dict[str, list[tuple[str, str, str]]]) -> str:
    names = list(results)
    rows = ["| Case | " + " | ".join(f"`{n}`" for n in names) + " |", "|---|" + "---|" * len(names)]
    for i, (key, _, _) in enumerate(results[names[0]]):
        cells = [f"{MARK[results[n][i][1]]} {results[n][i][2]}" for n in names]
        rows.append(f"| {key} | " + " | ".join(cells) + " |")
    scores = [f"{sum(o == 'pass' for _, o, _ in results[n])}/{len(results[n])}" for n in names]
    rows.append("| **Score** | " + " | ".join(scores) + " |")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmarks.run")
    parser.add_argument("--markdown", action="store_true", help="print a Markdown table")
    parser.add_argument("--check", action="store_true", help="fail if outcomes differ")
    parser.add_argument("--record", action="store_true", help="save outcomes to results.json")
    args = parser.parse_args(argv)

    results = {name: run(method) for name, method in METHODS.items()}
    if args.markdown:
        print(markdown(results))
    else:
        for name, rows in results.items():
            print(f"\n{name}: {METHODS[name].description}")
            for key, outcome, said in rows:
                print(f"  {MARK[outcome]} {key:<78} got {said}")
            print(f"  score · {sum(o == 'pass' for _, o, _ in rows)}/{len(rows)}")

    outcomes = {name: {key: outcome for key, outcome, _ in rows} for name, rows in results.items()}
    if args.record:
        RESULTS.write_text(json.dumps(outcomes, indent=2, ensure_ascii=False) + "\n")
    if args.check:
        recorded = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        if recorded != outcomes:
            print("\nOutcomes differ from results.json (run with --record if intended):")
            for name, got in outcomes.items():
                for key, outcome in got.items():
                    was = recorded.get(name, {}).get(key)
                    if was != outcome:
                        print(f"  {name} · {key}: recorded {was}, now {outcome}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
