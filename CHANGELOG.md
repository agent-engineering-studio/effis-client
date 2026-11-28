# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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
