# Benchmark

Answers of the EFFIS server, saved once, where the right reading is known.
Two ways of reading them: `effis-client`, and `plain`, what a careful script
does with `httpx`, `json` and `rasterio` and the column names of the EFFIS
page. `plain` is not a straw man: it fails only where the service does
something a client cannot guess.

```bash
make bench                                   # as in CI: outcomes must not change
uv run python -m benchmarks.run              # the table below, as text
```

| Case | `effis-client` | `plain` |
|---|---|---|
| fwi-matera-2026-11-01 · the FWI at [16.6, 40.6] is in [10.3, 10.4] | ✅ 10.34 | ✅ 10.34 |
| fwi-matera-2026-11-01 · the danger class at [16.6, 40.6] is Low | ✅ Low | ✅ Low |
| fwi-beyond-the-forecast · the FWI at [16.6, 40.6] is none | ✅ none | ❌ 0.00 |
| fwi-layer-not-defined · the FWI at [16.6, 40.6] is error | ✅ EffisError | ✅ RasterioIOError |
| fwi-truncated · the FWI at [16.6, 40.6] is error | ✅ EffisError | ✅ RasterioIOError |
| wfs-nrt-window · 1 perimeters from 2021-01-01 to 2021-12-31 | ✅ 1 | ❌ 0 |
| shapezip-modis-window · 2 perimeters from 2017-01-01 to 2017-12-31 | ✅ 2 | ❌ 0 |
| shapezip-nrt-window · 2 perimeters from 2013-01-01 to 2017-12-31 | ✅ 2 | ❌ 0 |
| wfs-xml-200 · an answer that is not data raises | ✅ EffisError | ✅ JSONDecodeError |
| matera-years · 2023: 1 fires, 160.0 ha | ✅ (1, 160.0) | ✅ (1, 160.0) |
| matera-years · 2026: 2 fires, 116.0 ha | ✅ (2, 116.0) | ✅ (2, 116.0) |
| matera-years · 2021 is absent, not zero | ✅ absent | ❌ (0, 0.0) |
| **Score** | 12/12 | 7/12 |

The five cases `plain` fails are the ones that produce a wrong number without
an error: a raster of zeros read as an FWI of 0, three date windows that keep
no fire because the column has another name in that format, and a year
without fires written as 0 ha.

The limit of this benchmark: 12 checks on 9 saved answers, all around Matera.
It tests the reading of the service, not the truth of the data: nothing here
says whether EFFIS mapped a fire well.

## Faithfulness of a text

`check_text` refuses a number that is nowhere in the facts. It cannot see a
number that is in the facts but said of the wrong thing. The set in
`benchmarks/faithful.json` measures that: three questions, the facts recorded
from the live service, and for each a faithful answer and one with known
faults, labelled number by number.

```bash
uv run python -m benchmarks.faithful --check
```

On the three answers with faults: the first has 4 wrong numbers out of 8 and
`check_text` refuses all 4; the second has 3 wrong out of 6 and `check_text`
refuses **none**, because every wrong number is somewhere in the sheet (the
highest FWI of the week given as the FWI of the day); the third says "0" for
a day that is not available, and `check_text` refuses it. So the check
catches invention, not a swap: a text about a fire sheet still needs a reader.

No model is called. Asking a model and having a second one label its numbers
is what the set of dpc-radar does; this one keeps to the part that is free
and repeatable.
