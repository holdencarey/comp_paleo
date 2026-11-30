#!/usr/bin/env python3
"""
load_tiputini.py — Load the Tiputini camera-trap records into PostgreSQL

Based on part2_DB/week09/load_tiputini_real.py, updated for the final-project
schema (sql/schema.sql). You normally don't run this by hand:
scripts/build_database.sh cleans the raw files, rebuilds the tables and then
calls this script.

Usage (from the part4_finalproject folder, with the venv active):
    python scripts/load_tiputini.py CAMERA_CSV LOCATIONS_CSV

Reads two files:
    CAMERA_CSV      camera trap records -> taxa, observers, deployments,
                    camera_detections
    LOCATIONS_CSV   lat/long of each monitoring station -> stations

Cleaning applied to the camera trap records:
    * Only mammals are loaded; birds and reptiles are skipped and counted.
    * Misspelled or mis-capitalised scientific names are corrected.
    * Records with no scientific name are mapped to the lowest higher taxon
      the common name allows (e.g. "Deer" -> genus Mazama); empty or
      unidentifiable videos are skipped and counted.
    * Dates are converted from M/D/YYYY to YYYY-MM-DD.
    * Counts: '9-Aug' (Excel turned the range "8-9" into a date) becomes 8,
      the conservative minimum; any other non-number becomes NULL, so the
      default of 1 is used.

Parents are always inserted before children (stations first, then a
deployment for every camera-period in the file, including weeks that only
filmed birds, then taxa and detections), so every foreign key points to a
row that already exists. Each detection is committed on its own; if one
breaks a constraint, conn.rollback() undoes only that row and the loader
moves on.

Requires config.py in the part4_finalproject folder, e.g.:
    DSN = "postgresql:///tiputini_final"
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

import psycopg2
import psycopg2.extras

# config.py lives one folder up (part4_finalproject/), not in scripts/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DSN  # noqa: E402  (import after the path is set)


# ── Taxonomy reference tables ─────────────────────────────────────────────────

# Every mammal recorded at TBS in the camera data: name -> (common name, rank).
# Anything not in this list is treated as a non-mammal and skipped.
MAMMALS = {
    "Ateles belzebuth":          ("White-bellied spider monkey", "species"),
    "Cebus yuracus":             ("Humboldt's white-fronted capuchin", "species"),
    "Cuniculus paca":            ("Lowland paca", "species"),
    "Dasyprocta fuliginosa":     ("Black agouti", "species"),
    "Dasypus novemcinctus":      ("Nine-banded armadillo", "species"),
    "Dicotyles tajacu":          ("Collared peccary", "species"),
    "Didelphis marsupialis":     ("Common opossum", "species"),
    "Eira barbara":              ("Tayra", "species"),
    "Hadrosciurus igniventris":  ("Northern Amazon red squirrel", "species"),
    "Hydrochoerus hydrochaeris": ("Capybara", "species"),
    "Leopardus pardalis":        ("Ocelot", "species"),
    "Mazama americana":          ("Red brocket", "species"),
    "Mazama nemorivaga":         ("Amazonian brown brocket", "species"),
    "Mazama zamora":             ("Zamora red brocket", "species"),
    "Myoprocta pratti":          ("Green acouchi", "species"),
    "Nasua nasua":               ("South American coati", "species"),
    "Panthera onca":             ("Jaguar", "species"),
    "Philander andersoni":       ("Anderson's four-eyed opossum", "species"),
    "Priodontes maximus":        ("Giant armadillo", "species"),
    "Puma concolor":             ("Puma", "species"),
    "Speothos venaticus":        ("Bush dog", "species"),
    "Tamandua tetradactyla":     ("Southern tamandua", "species"),
    "Tapirus terrestris":        ("Lowland tapir", "species"),
    # Higher taxa, used for records not identified to species
    "Mazama":                    ("Brocket deer", "genus"),
    "Rodentia":                  ("Rodents", "order"),
    "Didelphimorphia":           ("Opossums", "order"),
    "Mammalia":                  ("Mammals", "class"),
}

# Spelling mistakes found in the field data -> correct name
CORRECTIONS = {
    "Mazama american":       "Mazama americana",
    "Mazama spp.":           "Mazama",
    "Lepardus paradalis":    "Leopardus pardalis",
    "Myopracta pratti":      "Myoprocta pratti",
    "Temandua tetradactyla": "Tamandua tetradactyla",
}

# Records with no scientific name: common name -> lowest higher taxon possible.
# Common names not listed here (Unknown, None, Bird, Lizard...) are skipped.
UNIDENTIFIED = {
    "mouse":         "Rodentia",
    "deer":          "Mazama",
    "foal":          "Mazama",     # notes say "Red or Brown Brocket"
    "possum":        "Didelphimorphia",
    "large possum":  "Didelphimorphia",
    "mouse/possum":  "Mammalia",   # could be a rodent or an opossum
    "mouse/opussum": "Mammalia",
    "possom/mouse":  "Mammalia",
    "possum/mouse":  "Mammalia",
    "rodent/possum": "Mammalia",
    "mammal":        "Mammalia",
    "small mammal":  "Mammalia",
}

# Records with no scientific name whose common name shows they aren't mammals
NON_MAMMAL_WORDS = ("bird", "tinamou", "lizard", "dove", "quail", "guan")

# Count values that need a decision rather than a default
COUNT_FIXES = {
    "9-Aug": "8",   # Excel turned the range "8-9" into the date 9 August; keep the minimum
}


def standard_name(raw):
    """Fix spacing and capitalisation: 'Cuniculus Paca ' -> 'Cuniculus paca'."""
    words = raw.split()
    if not words:
        return ""
    words = [words[0].capitalize()] + [w.lower() for w in words[1:]]
    return " ".join(words)


def resolve_taxon(row):
    """Return (scientific_name, reason_skipped). Exactly one will be None."""
    raw = (row["ScientificName"] or "").strip()
    if raw.upper() in ("", "N/A"):
        common = (row["CommonName"] or "").strip().lower()
        if common in UNIDENTIFIED:
            return UNIDENTIFIED[common], None
        if any(word in common for word in NON_MAMMAL_WORDS):
            return None, "not a mammal"
        return None, "unidentified"
    name = standard_name(raw)
    name = CORRECTIONS.get(name, name)
    if name not in MAMMALS:
        return None, "not a mammal"
    return name, None


# ── Small helpers ─────────────────────────────────────────────────────────────

def clean(value):
    """Strip spaces; turn an empty cell into None (SQL NULL)."""
    if value is None:
        return None
    value = value.strip()
    return value or None


def first_line(error):
    """Postgres errors span several lines; keep just the main message."""
    return str(error).strip().splitlines()[0]


def us_date(text):
    """'6/9/2026' -> '2026-06-09'."""
    month, day, year = (int(part) for part in text.strip().split("/"))
    return f"{year:04d}-{month:02d}-{day:02d}"


def compact_date(text):
    """'20260607' -> '2026-06-07'."""
    return f"{text[:4]}-{text[4:6]}-{text[6:]}"


def read_rows(path):
    """Yield each row of a CSV file as a dict keyed by column name."""
    with open(path, newline="", encoding="utf-8") as fh:
        yield from csv.DictReader(fh)


def clean_count(raw, line_no, camera_file):
    """Return the count as a string of digits, or None to use the default of 1."""
    count = clean(raw)
    if count in COUNT_FIXES:
        print(f"  NOTE {camera_file} line {line_no}: count {count!r} "
              f"recorded as {COUNT_FIXES[count]}", file=sys.stderr)
        return COUNT_FIXES[count]
    if count is not None and (not count.isdigit() or int(count) < 1):
        print(f"  NOTE {camera_file} line {line_no}: count {count!r} "
              "is not a positive number, using default of 1", file=sys.stderr)
        return None
    return count


# ── Lookup-or-insert functions for parent tables ──────────────────────────────
# Each one checks the cache first, then the database, and only inserts if the
# record is truly new. `added` collects cache keys created during the current
# row, so they can be removed again if that row is rolled back.

def get_taxon(cur, cache, added, sci_name):
    if sci_name in cache:
        return cache[sci_name]
    cur.execute("SELECT taxon_id FROM taxa WHERE scientific_name = %s",
                (sci_name,))
    found = cur.fetchone()
    if found:
        cache[sci_name] = found["taxon_id"]
    else:
        common_name, rank = MAMMALS[sci_name]
        cur.execute(
            """INSERT INTO taxa (scientific_name, common_name, taxonomic_rank)
               VALUES (%s, %s, %s)
               RETURNING taxon_id""",
            (sci_name, common_name, rank))
        cache[sci_name] = cur.fetchone()["taxon_id"]
        added.append((cache, sci_name))
    return cache[sci_name]


def get_observer(cur, cache, added, name, affiliation=None):
    if name in cache:
        return cache[name]
    cur.execute("SELECT observer_id FROM observers WHERE name = %s", (name,))
    found = cur.fetchone()
    if found:
        cache[name] = found["observer_id"]
    else:
        cur.execute(
            """INSERT INTO observers (name, affiliation)
               VALUES (%s, %s)
               RETURNING observer_id""",
            (name, affiliation))
        cache[name] = cur.fetchone()["observer_id"]
        added.append((cache, name))
    return cache[name]


def get_deployment(cur, cache, added, row):
    # A deployment is one camera during one deployment period,
    # e.g. NWJ20 during DP20260607TO20260614
    camera_id = clean(row["CameraID"])
    period = clean(row["DeploymentPeriodID"])
    key = (camera_id, period)
    if key in cache:
        return cache[key]

    match = re.fullmatch(r"DP(\d{8})TO(\d{8})", period or "")
    if not match:
        raise ValueError(f"DeploymentPeriodID {period!r} is not DPyyyymmddTOyyyymmdd")
    start_date, end_date = compact_date(match[1]), compact_date(match[2])

    cur.execute(
        """SELECT deployment_id FROM deployments
           WHERE camera_id = %s AND start_date = %s""",
        (camera_id, start_date))
    found = cur.fetchone()
    if found:
        cache[key] = found["deployment_id"]
    else:
        # monitor_id is a foreign key: a station missing from the locations
        # file makes this INSERT fail, so the row is skipped and reported
        cur.execute(
            """INSERT INTO deployments
                   (camera_id, monitor_id, start_date, end_date)
               VALUES (%s, %s, %s, %s)
               RETURNING deployment_id""",
            (camera_id, clean(row["MonitorID"]), start_date, end_date))
        cache[key] = cur.fetchone()["deployment_id"]
        added.append((cache, key))
    return cache[key]


def undo_cache(added):
    """Forget IDs created during a row that was rolled back."""
    for cache, key in added:
        cache.pop(key, None)


# ── Loaders, one per file ─────────────────────────────────────────────────────

def load_stations(conn, cur, location_file, counts):
    """Insert every monitoring station. Parents first: deployments need these."""
    for row in read_rows(location_file):
        cur.execute(
            """INSERT INTO stations (monitor_id, lat, long, utm_x, utm_y)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (monitor_id) DO NOTHING""",
            (clean(row["MonitorID"]), clean(row["lat"]), clean(row["lon"]),
             clean(row["x_proj"]), clean(row["y_proj"])))
        counts["stations"] += cur.rowcount
    conn.commit()


def load_deployments(conn, cur, camera_file, caches, counts):
    """
    Create a deployment for EVERY camera-period in the file, before any
    filtering. A camera-week that only filmed birds still counts as sampling
    effort for mammals; skipping it would make detection rates too high.
    """
    for line_no, row in enumerate(read_rows(camera_file), start=2):
        added = []
        try:
            get_deployment(cur, caches["deployments"], added, row)
            conn.commit()
        except Exception as e:
            conn.rollback()
            undo_cache(added)
            counts["skipped"] += 1
            print(f"  SKIP {camera_file} line {line_no}: {first_line(e)}",
                  file=sys.stderr)
    counts["deployments"] = len(caches["deployments"])


def load_camera_traps(conn, cur, camera_file, caches, counts):
    for line_no, row in enumerate(read_rows(camera_file), start=2):
        sci_name, reason = resolve_taxon(row)
        if reason:
            counts["filtered"][reason] += 1
            continue

        count = clean_count(row["NumberOfIndividuals"], line_no, camera_file)

        added = []
        try:
            deployment_id = get_deployment(cur, caches["deployments"], added, row)
            taxon_id = get_taxon(cur, caches["taxa"], added, sci_name)
            observer = clean(row["IdentifiedBy"])
            observer_id = (get_observer(cur, caches["observers"], added, observer)
                           if observer else None)
            cur.execute(
                """INSERT INTO camera_detections
                       (deployment_id, taxon_id, identified_by, video_id,
                        detection_date, detection_time, number_of_individuals,
                        needs_review, notes)
                   VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s, 1), %s, %s)
                   ON CONFLICT (deployment_id, video_id, taxon_id) DO NOTHING""",
                (deployment_id, taxon_id, observer_id, clean(row["VideoID"]),
                 us_date(row["Date"]), clean(row["Time"]), count,
                 (row["NeedsReview"] or "").strip().upper() == "TRUE",
                 clean(row["Notes"])))
            if cur.rowcount == 0:
                counts["filtered"]["duplicate"] += 1
            counts["camera_detections"] += cur.rowcount
            conn.commit()
        except Exception as e:
            conn.rollback()
            undo_cache(added)
            counts["skipped"] += 1
            print(f"  SKIP {camera_file} line {line_no}: {first_line(e)}",
                  file=sys.stderr)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) != 3:
        sys.exit("Usage: python scripts/load_tiputini.py CAMERA_CSV LOCATIONS_CSV")
    camera_file, location_file = sys.argv[1], sys.argv[2]

    conn = psycopg2.connect(DSN, cursor_factory=psycopg2.extras.RealDictCursor)
    cur = conn.cursor()

    caches = {"taxa": {}, "observers": {}, "deployments": {}}
    counts = {"stations": 0, "deployments": 0, "camera_detections": 0, "skipped": 0,
              "filtered": Counter()}

    load_stations(conn, cur, location_file, counts)        # parents first
    load_deployments(conn, cur, camera_file, caches, counts)
    load_camera_traps(conn, cur, camera_file, caches, counts)
    conn.close()

    print("Python loader finished.")
    print(f"  stations loaded:            {counts['stations']}")
    print(f"  deployments loaded:         {counts['deployments']}")
    print(f"  camera detections loaded:   {counts['camera_detections']}")
    print("  camera records left out:")
    print(f"    not a mammal:             {counts['filtered']['not a mammal']}")
    print(f"    unidentified / empty:     {counts['filtered']['unidentified']}")
    print(f"    duplicate rows:           {counts['filtered']['duplicate']}")
    print(f"  rows rejected by constraints: {counts['skipped']}")


if __name__ == "__main__":
    main()
