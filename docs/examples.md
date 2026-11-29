# Examples

## Notebooks

Four notebooks, saved **with their results**: read them like an article, or
run them. They read the live service, so the numbers are those of the day
they were last run (28 November 2026).

1. [The burnt areas of a municipality](https://github.com/agent-engineering-studio/effis-client/blob/main/notebooks/01_burnt_areas_of_a_municipality.ipynb):
   Matera by name, hectares per year, the perimeters on a map, and a
   municipality with no fire listed.
2. [The official fire danger, today and over a season](https://github.com/agent-engineering-studio/effis-client/blob/main/notebooks/02_official_fire_danger.ipynb):
   the six classes, a day that is not there, and the 2026 season at Matera
   every third day.
3. [The context of a fire](https://github.com/agent-engineering-studio/effis-client/blob/main/notebooks/03_fire_context.ipynb):
   one fire and the eight days that led to it, a text checked against the
   sheet, and a fire older than the rasters.
4. [How much to trust the list](https://github.com/agent-engineering-studio/effis-client/blob/main/notebooks/04_how_much_to_trust.ipynb):
   the two burnt-area layers on one box: sizes, revisions, and how little
   they agree.

```bash
make lab          # JupyterLab on http://localhost:8884
make notebooks    # run them all again and save the results
```

## The page of a municipality

```bash
docker compose up     # http://localhost:3006
make demo             # the same, with uv
```

![The page for the municipality of Matera: the official fire danger of three days, burnt hectares per year, a map of the perimeters, the list of fires and how far to trust it](images/demo-comune.png)

What it shows: the official danger class of today and the next two days, the
hectares EFFIS lists year by year, the perimeters on a map, each fire with
what burnt, and how far the list reaches. "I giorni prima" reads the official
danger of the eight days that led to a fire.

What it does not show, on purpose: satellite hotspots, a risk for the place,
an alert. It is the page of one data source, not a monitor.

Set the place in `.env` (see `.env.example`): `EFFIS_CLIENT_PLACE` is the
municipality as EFFIS writes it, `EFFIS_CLIENT_LAT` and `EFFIS_CLIENT_LON`
where the danger is read.

## The command line

```bash
effis-client years --municipality Matera
effis-client danger --at 16.6043,40.6664
effis-client context --fire 740998
effis-client perimeters --bbox 16.4,40.5,16.8,40.8 --since 2021 > fires.geojson
effis-client check text.md facts.json
```

## For an assistant

```python
import httpx
from effis_client import ANSWER_RULES, Facts, bbox_from, explain_error

async with httpx.AsyncClient(timeout=60) as client:
    facts = Facts(client)
    await facts.burnt_areas(municipality="Matera", since=2021)
    await facts.burnt_areas(bbox=bbox_from(west=16.4, south=40.5, east=16.8, north=40.8))
    await facts.danger(16.6043, 40.6664, day="2026-08-14")
    await facts.fire_context_of("740998")
```

Three calls: `Facts.burnt_areas`, `Facts.danger`, `Facts.fire_context_of`.
Every answer names the layer it read and when, and how many requests it made.
`ANSWER_RULES` is the text to give the model that words the answer;
`explain_error(exc)` turns what the library refuses into words it can act on.
The library has no server of its own: a tool server can wrap each call in one
line. The agent skill is
at [`skills/effis-client/SKILL.md`](https://github.com/agent-engineering-studio/effis-client/blob/main/skills/effis-client/SKILL.md).
