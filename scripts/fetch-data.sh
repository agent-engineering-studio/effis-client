#!/bin/sh
# Save the burnt areas of the municipality as they are today: the perimeters
# as GeoJSON and the yearly totals as JSON. EFFIS revises its rows: a copy
# with a date is the only way to see later what changed.
#
#   scripts/fetch-data.sh
#
#   EFFIS_CLIENT_PLACE   the municipality, as EFFIS writes it (default Matera)
#   DATA_ROOT            the files go to $DATA_ROOT/effis-client (default ./data)
set -eu
cd "$(dirname "$0")/.."

PLACE="${EFFIS_CLIENT_PLACE:-Matera}"
OUT="${DATA_ROOT:-./data}/effis-client"
TODAY="$(date -u +%Y-%m-%d)"
NAME="$(printf '%s' "$PLACE" | tr ' A-Z' '-a-z')"
RUN="effis-client"
command -v effis-client >/dev/null 2>&1 || RUN="uv run effis-client"

mkdir -p "$OUT"
echo "The burnt areas of $PLACE, read on $TODAY, into $OUT"
$RUN perimeters --municipality "$PLACE" --layer modis > "$OUT/$NAME-perimeters-$TODAY.geojson"
$RUN years --municipality "$PLACE" > "$OUT/$NAME-years-$TODAY.json"
ls -l "$OUT"
