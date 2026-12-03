---
name: effis-client
description: Read burnt areas and the official fire danger of Europe from the open EFFIS services in Python with the effis-client library - burnt-area perimeters by box, municipality or fire id, hectares per year, land cover burnt, the Fire Weather Index at a point with its official class, the context of a fire, how far the data can be trusted. Use when code or an answer needs wildfire, burnt-area or fire-danger data for Italy or Europe, or mentions EFFIS, GWIS, FWI, Fire Weather Index, aree percorse dal fuoco, incendi boschivi or effis-client.
---

# effis-client

`effis-client` is a typed, async Python client for the open services of the
European Forest Fire Information System (`maps.effis.emergency.copernicus.eu`).
Use it rather than raw HTTP: the server is a MapServer full of traps (errors
served as HTTP 200, rasters of zeros for days without data, a date column
that changes name with the format). The library already handles them.

Full documentation: https://agentengineering.it/effis-client/ ·
everything as plain text: https://agentengineering.it/effis-client/llms-full.txt

## Setup

```bash
pip install effis-client             # burnt-area perimeters
pip install "effis-client[raster]"   # + the Fire Weather Index (numpy, rasterio)
pip install "effis-client[bulk]"     # + shapefile archives (geopandas, pyogrio, shapely)
```

Python 3.12 or newer. No account and no key: the data are open (CC BY 4.0,
credit "European Forest Fire Information System (EFFIS), Copernicus EMS").

## The data, in one paragraph

Two things. **Burnt-area perimeters**: polygons of mapped fires, from two
layers that are not the same data. `nrt.ba.poly` (the default) has the larger
fires from 2012 with an id, two dates and the area. `ms:modis.ba.poly`
(`MODIS_LAYER` at `EFFIS_WFS_URL`) starts in 2016, reaches down to a few
hectares, and names the municipality, the land cover that burnt and the day
of the last revision. **The official Fire Weather Index**: a daily raster of
the Canadian FWI System (FWI, FFMC, DMC, DC, ISI, BUI) on a 10 km weather
model, from 31 May 2024 to two days after today, with six official danger
classes.

## Rules

1. **Never invent or compute a number.** Quote what the library returns. For
   a text, run `check_text(text, facts)`: it lists the numbers that are not
   in the facts.
2. **No data is not zero.** `fetch_fwi` returns `None` for a day without a
   raster; `Facts` says `"available": false`; `burnt_by_year` leaves a year
   without fires out. Never write "no fire" or "low danger" for any of them.
3. **Say which layer.** The two burnt-area layers disagree: on one box in
   2026, 158 perimeters and 50,277 ha in `nrt.ba.poly`, 203 perimeters and
   15,488 ha in `ms:modis.ba.poly`. `nrt.ba.poly` also counts heat that is
   not burnt vegetation (255 "burnt areas" on the summit of Etna): for how
   much burnt, prefer `ms:modis.ba.poly`. A number without its layer is useless.
4. **The lists are partial.** EFFIS maps fires under about 30 ha only in
   part. `trust(features)` says how far a list reaches.
5. **Rows are revised.** `last_update` follows the fire by days in the
   current season and by years for past ones. Say when a number was read.
6. **The danger class is weather, not risk.** `effis_class(fwi)` is the
   official EFFIS class, the same thresholds over all of Europe. It is not an
   alert: for danger to people point to the regional civil protection and 112.
7. **Names are exact.** `fetch_where({"COMMUNE": "Matera"})` matches the name
   as EFFIS writes it, capitals included. An empty answer is "no fire listed
   or a different spelling", not "no fire".

## Recipes

```python
import asyncio
from datetime import date

import httpx

import effis_client as effis


async def main() -> None:
    async with httpx.AsyncClient(timeout=60) as client:
        # The fires EFFIS assigns to a municipality, and hectares per year.
        result = await effis.fetch_where(client, {"COMMUNE": "Matera"})
        print(effis.burnt_by_year(result.features))
        print(effis.trust(result.features))

        # Perimeters in a box (west, south, east, north) and a date window.
        box = (16.4, 40.5, 16.8, 40.8)
        larger = await effis.fetch_perimeters(client, box, start=date(2012, 1, 1), end=date.today())
        print(larger.fetched, larger.truncated, larger.pages)  # every page is read

        # The official FWI at a point (lon, lat), today and the next two days.
        point = (16.6043, 40.6664)
        for day in effis.outlook_days(date.today()):
            values = await effis.fetch_fwi(client, day, [point], effis.facts.box_around(point))
            if values is None:
                print(day, "not available")
            else:
                print(day, values[point], effis.effis_class(values[point]))

        # The same as facts, with sources: what an assistant should quote.
        facts = effis.Facts(client)
        print(await facts.burnt_areas(municipality="Matera"))
        print(await facts.danger(*point))
        print(await facts.fire_context_of("740998"))  # 24 requests


asyncio.run(main())
```

Command line: `effis-client years --municipality Matera`,
`effis-client danger --at 16.6043,40.6664`, `effis-client context --fire 740998`,
`effis-client perimeters --bbox 16.4,40.5,16.8,40.8 > fires.geojson`,
`effis-client check text.md facts.json`.

For an assistant: `effis.ANSWER_RULES` is the text to give the model that
words the answer; `effis.bbox_from(west=..., south=..., east=..., north=...)`
builds a box from four edges; `facts.danger(lon, lat, day="2026-08-14")`
takes a date or its ISO text; `effis.explain_error(exc)` turns what the
library refuses into words. The library has no server of its own.

## Traps the library handles (do not work around it)

- `/gwis/ows` hangs; a wrong layer name closes the connection; `CQL_FILTER` is
  ignored; `bbox` and `filter` together kill the connection (`filter` alone
  works: `fetch_where`).
- Errors are HTTP 200 with an XML body: `EffisError`.
- An FWI raster of zeros is no data; the sea is zero in every component
  (`fwi_chain` drops it).
- The capabilities advertise FWI from 2018; the rasters start on 2024-05-31.
- In a shapefile download the date column is `FIREDATE` or `initialdat` (DBF
  cuts names at 10 characters): `filter_features` knows both.

## What it is not

No satellite hotspots (use `firms-client`), no risk score, no alert, no
forecast beyond two days, no fires under the size EFFIS maps (use the
regional registers of burnt areas).
