"""The ``effis-client`` command.

* ``effis-client perimeters (--bbox W,S,E,N | --municipality NAME) [--since 2021]
  [--layer nrt|modis]``: burnt-area perimeters as GeoJSON on standard output.
* ``effis-client years (--municipality NAME [--province NAME] | --bbox W,S,E,N)``:
  fires and hectares per year, what burnt and how far the list reaches, as
  JSON (:meth:`effis_client.facts.Facts.burnt_areas`).
* ``effis-client danger --at LON,LAT [--day YYYY-MM-DD]``: the official fire
  danger of a day and the two after it (extra ``raster``).
* ``effis-client context --fire ID [--whole-chain]``: one fire
  and the official danger of the days that led to it (extra ``raster``).
* ``effis-client check text.md facts.json``: are all the numbers of a text in
  the facts? For a text written, or rewritten, by someone else.

Every command that asks EFFIS prints JSON and nothing else on standard
output; errors go to standard error with exit status 1.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from limen_common.geo import BBox

from effis_client.errors import EffisError
from effis_client.facts import Facts
from effis_client.perimeters import (
    EFFIS_WFS_URL,
    LAYER,
    MODIS_LAYER,
    WFS_URL,
    fetch_perimeters,
    fetch_where,
    in_municipality,
)

#: ``--layer``: the endpoint and the layer of each of the two burnt-area layers.
LAYERS = {"nrt": (WFS_URL, LAYER), "modis": (EFFIS_WFS_URL, MODIS_LAYER)}


def _bbox(text: str) -> BBox:
    try:
        west, south, east, north = (float(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a box is W,S,E,N in degrees: {text!r}") from None
    if not (west < east and south < north):
        raise argparse.ArgumentTypeError(f"a box is W,S,E,N with W < E and S < N: {text!r}")
    try:
        return BBox.of(west, south, east, north)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{exc}: {text!r}") from None


def _point(text: str) -> tuple[float, float]:
    try:
        lon, lat = (float(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a point is LON,LAT in degrees: {text!r}") from None
    return (lon, lat)


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"a day is YYYY-MM-DD: {text!r}") from None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="effis-client",
        description="Burnt areas and official fire danger from the open EFFIS services.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    perimeters = commands.add_parser("perimeters", help="burnt-area perimeters, as GeoJSON")
    perimeters.add_argument("--bbox", type=_bbox, metavar="W,S,E,N")
    perimeters.add_argument("--since", type=int, metavar="YEAR", help="fires from this year on")
    perimeters.add_argument("--until", type=int, metavar="YEAR", help="fires up to this year")
    perimeters.add_argument(
        "--layer",
        choices=sorted(LAYERS),
        default="nrt",
        help="nrt: larger fires since 2012; modis: with municipality and land cover (default nrt)",
    )
    perimeters.add_argument(
        "--municipality", help="this municipality, as EFFIS writes it (layer modis)"
    )

    years = commands.add_parser("years", help="fires and hectares per year, as JSON")
    years.add_argument("--municipality", help="the name as EFFIS writes it: Matera")
    years.add_argument("--province", help="to tell two places of the same name apart")
    years.add_argument("--bbox", type=_bbox, metavar="W,S,E,N", help="or a box")
    years.add_argument("--since", type=int, metavar="YEAR")

    danger = commands.add_parser("danger", help="the official fire danger at a point")
    danger.add_argument("--at", type=_point, required=True, metavar="LON,LAT")
    danger.add_argument("--day", type=_day, metavar="YYYY-MM-DD", help="default: today, UTC")

    context = commands.add_parser("context", help="one fire and the danger that led to it")
    context.add_argument("--fire", required=True, metavar="ID", help="an id `years` listed")
    context.add_argument(
        "--whole-chain", action="store_true", help="the six components for every day"
    )

    check = commands.add_parser("check", help="are the numbers of a text in the facts?")
    check.add_argument("text", type=Path)
    check.add_argument("facts", type=Path)
    return parser


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=60.0)


def _ask(question: Callable[[httpx.AsyncClient], Awaitable[Any]]) -> Any:
    async def answer() -> Any:
        async with _client() as client:
            return await question(client)

    return asyncio.run(answer())


def _print(answer: Any) -> int:
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


def _perimeters(args: argparse.Namespace) -> int:
    start = date(args.since or 2000, 1, 1)
    end = date(args.until or date.today().year, 12, 31)
    if args.municipality and args.layer != "modis":
        raise ValueError("only the layer modis names a municipality: add --layer modis")
    if args.bbox is None and not args.municipality:
        raise ValueError("say where: --bbox W,S,E,N, or --municipality NAME --layer modis")
    url, layer = LAYERS[args.layer]

    async def question(client: httpx.AsyncClient) -> Any:
        if args.bbox is None:
            return await fetch_where(client, {"COMMUNE": args.municipality}, start=start, end=end)
        return await fetch_perimeters(client, args.bbox, start=start, end=end, url=url, layer=layer)

    result = _ask(question)
    features = result.features
    if args.municipality and args.bbox is not None:
        features = in_municipality(features, args.municipality)
    if result.truncated:
        print(
            f"effis-client: the answer is cut after {result.pages} pages: ask for a smaller box",
            file=sys.stderr,
        )
    return _print({"type": "FeatureCollection", "features": features})


def _years(args: argparse.Namespace) -> int:
    return _print(
        _ask(
            lambda client: Facts(client).burnt_areas(
                municipality=args.municipality,
                province=args.province,
                bbox=args.bbox,
                since=args.since,
            )
        )
    )


def _danger(args: argparse.Namespace) -> int:
    lon, lat = args.at
    return _print(_ask(lambda client: Facts(client).danger(lon, lat, day=args.day)))


def _context(args: argparse.Namespace) -> int:
    return _print(
        _ask(
            lambda client: Facts(client).fire_context_of(
                args.fire, chain_every_day=args.whole_chain
            )
        )
    )


def _check(args: argparse.Namespace) -> int:
    from effis_client.check import check_text

    strangers = check_text(args.text.read_text(), json.loads(args.facts.read_text()))
    if strangers:
        print("numbers that are not in the facts: " + ", ".join(strangers), file=sys.stderr)
        return 1
    print("every number of the text is in the facts")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command; the exit status (0: done)."""
    args = _parser().parse_args(argv)
    run = {
        "perimeters": _perimeters,
        "years": _years,
        "danger": _danger,
        "context": _context,
        "check": _check,
    }[args.command]
    try:
        return run(args)
    except ImportError as exc:
        print(f"{exc}: pip install 'effis-client[raster]'", file=sys.stderr)
    except (EffisError, OSError, httpx.HTTPError, ValueError) as exc:
        print(f"effis-client: {exc}", file=sys.stderr)
    return 1


__all__ = ["main"]
