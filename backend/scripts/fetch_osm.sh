#!/usr/bin/env bash
# Download Calgary's street + path network from OpenStreetMap.
# Output: data/calgary.osm
#
#   bash scripts/fetch_osm.sh
#
# Source order:
#   1. BBBike's weekly Calgary extract, a static file (~110 MB compressed).
#      Covers lat 50.86..51.22, lon -114.31..-113.76.
#   2. Public Overpass servers, as a fallback. They are often at capacity and
#      ask bulk users to go elsewhere, so they are not the first choice.
#
# Setting BBOX or OVERPASS skips the extract, because its bounds are fixed.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data

# overpass-api.de answers 406 to curl's default User-Agent.
UA="osm-extract-fetch/1.0"
EXTRACT="${OSM_EXTRACT:-https://download.bbbike.org/osm/bbbike/Calgary/Calgary.osm.gz}"

if [ -z "${BBOX:-}" ] && [ -z "${OVERPASS:-}" ]; then
  echo "Fetching the Calgary extract from $EXTRACT ..."
  if curl -fSL --retry 2 --max-time 1200 -A "$UA" "$EXTRACT" -o data/calgary.osm.gz.tmp \
     && gunzip -c data/calgary.osm.gz.tmp > data/calgary.osm.tmp \
     && grep -q "<way" data/calgary.osm.tmp; then
    mv data/calgary.osm.tmp data/calgary.osm
    rm -f data/calgary.osm.gz.tmp
    ls -lh data/calgary.osm
    exit 0
  fi
  rm -f data/calgary.osm.gz.tmp
  echo "  the extract failed, trying Overpass..."
fi

# City of Calgary limits plus a small margin (south, west, north, east)
BBOX="${BBOX:-50.84,-114.32,51.22,-113.85}"
SERVERS="${OVERPASS:-https://overpass-api.de/api/interpreter https://overpass.kumi.systems/api/interpreter https://overpass.private.coffee/api/interpreter}"

QUERY="[out:xml][timeout:900][maxsize:2147483648];
(
  way[\"highway\"](${BBOX});
);
(._;>;);
out body;"

for S in $SERVERS; do
  echo "Fetching Calgary streets from $S (can take 2-6 minutes)..."
  if curl -fSL --retry 2 --max-time 1200 -A "$UA" --data-urlencode "data=${QUERY}" "$S" -o data/calgary.osm.tmp \
     && grep -q "<way" data/calgary.osm.tmp; then
    mv data/calgary.osm.tmp data/calgary.osm
    ls -lh data/calgary.osm
    exit 0
  fi
  echo "  that server failed, trying the next one..."
done
rm -f data/calgary.osm.tmp
echo "All download sources failed. Try again in a few minutes." >&2
exit 1
