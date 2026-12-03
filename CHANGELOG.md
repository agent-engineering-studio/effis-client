# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.0] - 2026-12-03

### Fixed

- Burnt-area perimeters are no longer cut silently inside the date window
  (#13). `fetch_perimeters`, `fetch_where` and `Facts` page with
  `startindex` until a page comes back empty: the server stops at
  `maxfeatures` and the window is applied after it. A short page is not
  taken as the end, because the pages of `ms:modis.ba.poly` come short and
  overlap (measured on 2026-12-03); they are merged by id. After
  `max_pages` (new, `DEFAULT_MAX_PAGES` = 20) pages that all added fires the
  result is `truncated=True`. `Perimeters` gains `pages`; `read_pages` is
  the loop for a caller that sends its own requests.
- The FWI of a day is no longer served from a stale cache (#14): `Facts`
  keys its rasters by the issue day of the forecast as well as by the day,
  so a day ahead is read again once a newer run replaces it, and keeps at
  most `max_rasters` (new, `MAX_RASTERS` = 256), least recently used first.

### Added

- Every day of `Facts.danger` and `Facts.fire_context` carries `issued_at`
  (the day of the run) and `lead_days` (0 to 2), so the official FWI can be
  verified by lead time (#14). EFFIS publishes no issue time (no TIFF tag,
  no header, only the last day of the outlook in the capabilities): it is
  inferred from the reading by `forecast_issue(day, today)` / `Issue`, and
  the docs say so. `FIRST_DAY` (2024-05-31) is documented as the earliest
  backtest date.
- `retry=` on `fetch_perimeters`, `fetch_where` and `fetch_fwi`: a
  `limen_common.http.RetryPolicy` around each request (default `None`, one
  try, as before).
- `effis_class` and `EFFIS_FWI_CLASSES` (from `limen_common.danger`), and
  `BBox` (from `limen_common.geo`), re-exported.

### Changed

- The library is built on [limen-common](https://github.com/agent-engineering-studio/limen-common)
  (#15), a new dependency (`limen-common[http]` 0.1):
  - **`Facts` now retries**: 429, 500, 502, 503, 504 and transport errors
    are tried again three times with a doubling wait from 1 s
    (`limen_common.http`); `Facts(retry=None)` restores one try each.
  - **The danger class is lower case**: `Facts` answers `"very high"`, not
    `"Very High"` (`limen_common.danger`); `ANSWER_RULES`, the demo and the
    benchmark follow. `danger_class`, `DANGER_CLASSES` and `DangerClass`
    stay as thin aliases in title case for this minor release, warn with
    `DeprecationWarning`, and go in 0.6.0. An invalid FWI still raises
    `ValueError`, with the message of limen-common.
  - The 90th percentile of `trust` is taken with
    `limen_common.stats.quantile(..., method="nearest")`: still nearest
    rank, the same numbers (checked for every list length up to 20,000).
    `effis_client.trust.percentile` is kept as an alias.
  - The three box types (`perimeters.BBox`, `fwi.BBox`, `facts.BBox`) are
    `limen_common.geo.BBox`; a plain 4-tuple is still accepted. A box is now
    checked before a request is sent: a side out of range or upside down
    raises `ValueError`. `bbox_from` and `box_around` return a `BBox`.
- A paged read costs one more request (the empty page): `burnt_areas` is 2
  requests, `fire_context_of` 24 (52 with the whole chain).

## [0.4.0] - 2026-11-29

### Removed

- The MCP server (`effis_client.mcp_server`, `effis-client mcp`, the extra of
  the same name, the Compose service and the `make` target): the library
  handles data only. A tool server lives elsewhere and calls the functions
  below, one line per tool.

### Added

- `ANSWER_RULES`: the rules for wording an answer from the facts (the
  instructions the server gave the model), for whoever builds an assistant or
  a tool server on these functions.
- `bbox_from(west, south, east, north)`: a box from four separate edges,
  `None` when none is given, `ValueError` when only some are or they are
  out of order.
- `explain_error(exc)`: what a refusal of the library (`EffisError`,
  `ValueError`, `httpx.HTTPError`, a missing extra) means, in words; `None`
  for anything else.

### Changed

- `Facts.danger` takes `day` as a date or as its ISO text (`"2026-08-14"`).
## [0.3.0] - 2026-11-28

### Added

- The richer burnt-area layer, `ms:modis.ba.poly` at `/effis`: `MODIS_LAYER`
  and `EFFIS_WFS_URL` for `fetch_perimeters`. `PerimeterAttributes` gains
  `municipality`, `final_date`, `last_update`, `land_cover` (percent of the
  burnt area per cover, `LAND_COVER_FIELDS`) and `natura2000_pct`; they stay
  empty on `nrt.ba.poly`. The reference says which layer answers which
  question.
- `in_municipality` and `burnt_by_year` / `YearTotal`: the fires EFFIS
  assigns to a municipality, and fires and hectares per year. A year with no
  fire is absent, not zero.
- `danger_class` / `DANGER_CLASSES` / `DangerClass`: the six official EFFIS
  classes of the FWI, with the thresholds of its technical background page.
- `outlook_days` / `OUTLOOK_DAYS`: the days the FWI service has a forecast
  for, today and the next two.
- `fetch_where` / `where_params`: perimeters by property value, filtered by
  the server with no box (`{"COMMUNE": "Matera"}`, `{"id": "740998"}`).
  `MODIS_FIRST_YEAR` records where the richer layer starts.
- `trust` / `Trust`: how far a list of perimeters reaches (first year,
  smallest fire mapped, share under 30 ha, days from a fire to the last
  revision of its row).
- `Facts`: `burnt_areas`, `danger`, `fire_context` and `fire_context_of` as
  plain dictionaries with the layer read, the time of reading and the number
  of requests made. A day without a raster is "not available", never zero.
- The fire context: one perimeter with the official FWI and danger class of
  its start day and the seven days before, at the centre of the perimeter.
- `check_text` / `numbers`: the numbers of a text that are not in the facts.
- An MCP server (`effis-client mcp`, extra `mcp`; `--http` on port 8771) with
  the tools `burnt_areas`, `fire_danger` and `fire_context`.
- The `effis-client` command: `perimeters`, `years`, `danger`, `context`,
  `check`, `mcp`.
- `FIRST_DAY`: the FWI rasters start on 2024-05-31, not in 2018 as the
  capabilities say.
- A page for a municipality (`demo/`, port 3006), `Dockerfile` and
  `compose.yaml` with fixed container names, four numbered notebooks
  (`make lab`, port 8884), `publiccode.yml`, `SECURITY.md`, `.env.example`.
- A benchmark of known cases and a faithfulness set for texts, both in CI
  (`make bench`); `llms.txt`, `llms-full.txt` and the agent skill built with
  the site.
- A test that the package imports no sister library, no `limen` and no
  `limen_core`, and that `import effis_client` loads none of the extras.

### Changed

- `make check` also runs the benchmark; `make help` lists the targets.
- The reference says that the two burnt-area layers do not count the same
  fires (158 perimeters and 50,277 ha against 203 and 15,488 ha on one box in
  2026) and that `nrt.ba.poly` counts heat that is not burnt vegetation (255
  perimeters and 135,917 ha on the summit of Etna, against 6 fires in the
  richer layer); the roadmap drops the EFFIS hotspot layers: they are the FIRMS
  detections, served by firms-client.

### Fixed

- `filter_features` matches the date column without regard to case and knows
  `initialdate` and its DBF-cut form `initialdat`. Checked on the two archives
  EFFIS serves as `SHAPEZIP`: `ms:modis.ba.poly` writes `FIREDATE`,
  `nrt.ba.poly` writes `initialdat`, and 0.2.0 dropped every row of both under
  a date bound.
- `feature_date` and `perimeter_attributes` read `initialdat` too.

## [0.2.0] - 2026-11-28

EFFIS logic that Limen still carried, moved here so Limen keeps only its
wiring (retry, degradation, logging). Each function is checked against
Limen's implementation at 3b0e1ee (`make parity`).

### Added

- `perimeter_attributes` / `PerimeterAttributes`: id, start day, area in
  hectares, country and province of a feature, read from whichever field the
  WFS layer or a bulk file uses. Plain types, no geometry.
- `effis_client.bulk` (extra `bulk`): `read_shapefile_zip` turns a zipped
  EFFIS shapefile into GeoJSON features in EPSG:4326, refusing path-traversal
  entries; `filter_features` filters them by bbox and start day.
- `fwi_chain`: per-component samples of one day regrouped by point, with the
  sea mask (an FFMC of zero) removed.

### Changed

- `sample_fwi` raises `EffisError` on bytes that do not open as a raster (a
  truncated body declared `image/tiff`) instead of `rasterio`'s own error, so
  a caller no longer needs to import `rasterio` to catch it.

## [0.1.2] - 2026-11-02

### Fixed

- `parse_perimeters` raises `EffisError` on valid JSON that is not a
  FeatureCollection (`[]`, `null`, a string, non-object features or
  properties) instead of an `AttributeError`, so callers catching
  `EffisError` see every bad body.
- `feature_date` returns `None` for non-object properties instead of raising.

## [0.1.1] - 2026-11-02

### Changed

- Detailed README: diagrams of the architecture, request flows, FWI chain
  and error model; figures rendered from live EFFIS data; a cookbook of
  examples; API reference. Images use absolute URLs so they render on PyPI.
- `docs/scripts/` regenerates the README figures.

## [0.1.0] - 2026-11-02

### Added

- Burnt-area perimeters from the EFFIS WFS: `fetch_perimeters`, with the
  pure `perimeters_params` / `parse_perimeters` / `feature_date`. Dates are
  filtered locally; `Perimeters.truncated` flags a response at the cap.
- The official FWI chain from the EFFIS WMS: `fetch_fwi`, with the pure
  `fwi_params` / `check_tiff` / `sample_fwi` (extra `raster`). An all-zero
  raster is `None`, not a calm day.
- `EffisError` for MapServer errors served as HTTP 200, with the exception
  code and message extracted.
- Extracted from Limen (`src/limen/integrations/effis/` at 97ed93e) and
  relicensed under Apache-2.0 by its sole author; the API is new: the
  caller's `httpx.AsyncClient` is injected and errors propagate instead of
  degrading to an empty result.
