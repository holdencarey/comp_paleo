#!/usr/bin/env bash
# =============================================================================
# build_database.sh — Rebuild the Tiputini camera-trap database from raw CSVs
# Author: Holden Carey
#
# One command takes the raw field files to a fully loaded PostgreSQL database:
#   1. check that the needed tools are installed
#   2. validate the raw CSV files (header + number of columns on every row)
#   3. clean them (line endings, trailing spaces, blank and duplicate lines)
#   4. create the database if it doesn't exist yet
#   5. (re)build the tables from sql/schema.sql
#   6. load the cleaned data with scripts/load_tiputini.py
#   7. print a row count for every table
#
# Usage (from the part4_finalproject folder, with the venv active):
#   bash scripts/build_database.sh
#
# Safe to re-run: schema.sql drops and recreates every table, so each run
# starts from empty tables and gives the same result.
#
# No passwords here: psql connects as your Linux user (peer authentication).
# Use a different database name with:  DB_NAME=my_db bash scripts/build_database.sh
# =============================================================================

# Stop on any error (-e), on unset variables (-u), and if any command in a
# pipeline fails (-o pipefail), instead of carrying on with bad data.
set -euo pipefail

# ── Settings ─────────────────────────────────────────────────────────────────
# Work from the project folder no matter where the script is called from.
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

DB_NAME="${DB_NAME:-tiputini_final}"
RAW_DIR="data/raw"
OUT_DIR="data/processed"

CAMERA_FILE="RecordOfSightings.csv"
CAMERA_HEADER="MonitorID,CameraID,DeploymentPeriodID,VideoID,Date,Time,CommonName,ScientificName,NumberOfIndividuals,IdentifiedBy,NeedsReview,Notes"
LOCATION_FILE="monitor_locations.csv"
LOCATION_HEADER="MonitorID,lat,lon,y_proj,x_proj"

# Small helpers for readable output
step() { echo; echo "== $* =="; }
die()  { echo "ERROR: $*" >&2; exit 1; }


# ── 1. Check tools ───────────────────────────────────────────────────────────
# Fail early with a clear message rather than halfway through the load.
step "1/7 Checking tools"
for tool in psql createdb python3 sed awk; do
    command -v "$tool" > /dev/null || die "'$tool' is not installed or not on PATH"
done
python3 -c "import psycopg2" 2> /dev/null \
    || die "Python can't import psycopg2. Activate the venv: source .venv/bin/activate"
[[ -f config.py ]] \
    || die "config.py not found. Create it with:  cp config.example.py config.py"
grep -q "$DB_NAME" config.py \
    || die "config.py does not point at database '$DB_NAME'; the loader would fill the wrong database"
echo "OK: psql, createdb, python3 + psycopg2, sed, awk, config.py"


# ── 2. Validate the raw files ────────────────────────────────────────────────
# Same idea as part1_OS/week04/validate_tsv.sh: the header must be exactly what
# the loader expects, and every row must have the same number of columns.
# Text inside "double quotes" may contain commas (e.g. in Notes), so quoted
# text is removed before counting commas.
validate_csv() {
    local file="$1" expected_header="$2"
    [[ -f "$file" ]] || die "missing input file: $file"

    local header
    header="$(head -n 1 "$file" | sed -e 's/^\xEF\xBB\xBF//' -e 's/\r$//')"
    [[ "$header" == "$expected_header" ]] \
        || die "$file: unexpected header
  expected: $expected_header
  found:    $header"

    local n_cols bad_rows n_rows
    n_cols="$(awk -F, '{ print NF; exit }' <<< "$expected_header")"
    bad_rows="$(sed -E 's/"[^"]*"//g' "$file" \
                | awk -F, -v n="$n_cols" 'NR > 1 && NF != n { bad++ } END { print bad + 0 }')"
    n_rows="$(awk 'END { print NR - 1 }' "$file")"
    [[ "$bad_rows" -eq 0 ]] || die "$file: $bad_rows rows do not have $n_cols columns"

    echo "PASS: $file — $n_rows rows, $n_cols columns"
}

step "2/7 Validating raw files"
validate_csv "$RAW_DIR/$CAMERA_FILE"   "$CAMERA_HEADER"
validate_csv "$RAW_DIR/$LOCATION_FILE" "$LOCATION_HEADER"


# ── 3. Clean the raw files ───────────────────────────────────────────────────
# The raw files are never edited; cleaned copies go to data/processed/.
#   sed: remove a byte-order mark (Excel adds one), Windows \r line endings,
#        and trailing spaces
#   awk: drop blank lines and exact duplicate lines (keeps the first copy)
clean_csv() {
    local in_file="$1" out_file="$2"
    sed -e '1s/^\xEF\xBB\xBF//' -e 's/\r$//' -e 's/[[:space:]]*$//' "$in_file" \
        | awk 'NF > 0 && !seen[$0]++' > "$out_file"

    local before after
    before="$(awk 'NF > 0 { n++ } END { print n + 0 }' "$in_file")"
    after="$(awk 'END { print NR }' "$out_file")"
    echo "$in_file -> $out_file  ($((before - after)) duplicate line(s) removed)"
}

step "3/7 Cleaning raw files"
mkdir -p "$OUT_DIR"
clean_csv "$RAW_DIR/$CAMERA_FILE"   "$OUT_DIR/$CAMERA_FILE"
clean_csv "$RAW_DIR/$LOCATION_FILE" "$OUT_DIR/$LOCATION_FILE"


# ── 4. Create the database if it doesn't exist ───────────────────────────────
# psql -lqtA lists databases as "name|owner|..."; keep the name column only.
step "4/7 Checking database '$DB_NAME'"
if psql -X -lqtA | cut -d '|' -f 1 | grep -qx "$DB_NAME"; then
    echo "Database '$DB_NAME' already exists"
else
    createdb "$DB_NAME"
    echo "Created database '$DB_NAME'"
fi


# ── 5. Build the tables ──────────────────────────────────────────────────────
# ON_ERROR_STOP makes psql exit with an error (and stop this script) if any
# statement in schema.sql fails, instead of printing the error and moving on.
step "5/7 Building tables from sql/schema.sql"
psql -X -q -v ON_ERROR_STOP=1 -d "$DB_NAME" -f sql/schema.sql
echo "Tables dropped and recreated"


# ── 6. Load the data ─────────────────────────────────────────────────────────
# The taxonomy cleaning (spelling fixes, mammals only, lowest taxon possible)
# is easier to read in Python, so that part lives in the loader.
step "6/7 Loading data"
python3 scripts/load_tiputini.py "$OUT_DIR/$CAMERA_FILE" "$OUT_DIR/$LOCATION_FILE"


# ── 7. Report ────────────────────────────────────────────────────────────────
step "7/7 Rows per table"
psql -X -d "$DB_NAME" -c "
    SELECT 'taxa' AS table_name, count(*) AS n_rows FROM taxa
    UNION ALL SELECT 'observers',         count(*) FROM observers
    UNION ALL SELECT 'stations',          count(*) FROM stations
    UNION ALL SELECT 'deployments',       count(*) FROM deployments
    UNION ALL SELECT 'camera_detections', count(*) FROM camera_detections
    UNION ALL SELECT 'occurrences (future work)', count(*) FROM occurrences
    UNION ALL SELECT 'events (future work)',      count(*) FROM events;"

psql -X -d "$DB_NAME" -tAc "SELECT 'Total sampling effort: ' || sum(trap_nights) || ' trap-nights' FROM deployments;"
echo
echo "Done. Database '$DB_NAME' is ready."
