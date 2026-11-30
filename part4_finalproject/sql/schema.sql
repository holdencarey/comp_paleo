-- sql/schema.sql
-- Tiputini Mammalian Database — final project version
-- Author: Holden Carey
--
-- Builds on the Week 9 PostgreSQL schema (part2_DB/week09/schemaweek09.sql).
-- Changes for the final project:
--   * NEW stations table: each monitoring station (MON01-MON20) and its
--     coordinates are stored once. Before, lat/long were copied onto every
--     deployment, so one station's coordinates were repeated 4 times.
--   * deployments.monitor_id is now a required foreign key to stations,
--     and deployments loses its own lat/long columns.
--   * deployments gets UNIQUE (camera_id, start_date), so the database itself
--     (not just the loader) blocks a deployment from being entered twice.
--   * deployments gets trap_nights, computed by Postgres from the two dates.
--   * camera_detections gets detected_at, a real TIMESTAMP computed from
--     detection_date + detection_time.
--   * taxa.scientific_name must have no leading/trailing spaces (from the
--     Week 8 field specifications).
--   * The human-activity tables (person, events, event_taxa, event_persons)
--     and occurrences are kept but left EMPTY: no real data yet (future work).
--
-- Run with:  psql -d tiputini_final -f sql/schema.sql
-- (scripts/build_database.sh runs this for you)

SET client_min_messages = warning;   -- hide 'table does not exist, skipping' notices

-- Drop in reverse dependency order (children before parents).
-- This makes the script safe to re-run: every run starts from empty tables.
DROP TABLE IF EXISTS event_persons;
DROP TABLE IF EXISTS event_taxa;
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS occurrences;
DROP TABLE IF EXISTS camera_detections;
DROP TABLE IF EXISTS deployments;
DROP TABLE IF EXISTS stations;
DROP TABLE IF EXISTS observers;
DROP TABLE IF EXISTS person;
DROP TABLE IF EXISTS taxa;


-- taxa
-- Each mammal taxon recorded at TBS, at the lowest rank it could be identified to.
CREATE TABLE taxa (
    taxon_id        SERIAL  PRIMARY KEY,           -- surrogate key: names change with taxonomic revision

    scientific_name TEXT    NOT NULL UNIQUE
                    CHECK (length(trim(scientific_name)) > 0
                           AND scientific_name = trim(scientific_name)),  -- 'Tayassu pecari ' can't sneak past UNIQUE

    taxonomic_rank  TEXT    NOT NULL DEFAULT 'species'
                    CHECK (taxonomic_rank IN ('species','genus','family','order','class')),

    common_name     TEXT                           -- NULL permitted: many taxa have no common name
);


-- observers
-- Researchers who identify videos and record sightings/events.
CREATE TABLE observers (
    observer_id     SERIAL  PRIMARY KEY,
    name            TEXT    NOT NULL
                    CHECK (length(trim(name)) > 0),
    affiliation     TEXT                           -- NULL permitted: not recorded
);


-- stations
-- Each fixed monitoring station on the camera grid. A station exists
-- independently of which camera is strapped to its tree in a given week.
CREATE TABLE stations (
    monitor_id      TEXT    PRIMARY KEY            -- natural key: field label (MON01...), stable and unique
                    CHECK (length(trim(monitor_id)) > 0),
    lat             DOUBLE PRECISION NOT NULL
                    CHECK (lat BETWEEN -1.0 AND -0.3),      -- TBS box: catches a dropped minus sign
    long            DOUBLE PRECISION NOT NULL
                    CHECK (long BETWEEN -76.6 AND -75.7),   -- TBS box: catches swapped lat/long
    utm_x           DOUBLE PRECISION,              -- projected coordinates (m), from monitor_locations.csv
    utm_y           DOUBLE PRECISION
);


-- deployments
-- One camera at one station for one period of time.
CREATE TABLE deployments (
    deployment_id   SERIAL  PRIMARY KEY,           -- surrogate key: camera_id is reused every time a camera moves

    camera_id       TEXT    NOT NULL
                    CHECK (length(trim(camera_id)) > 0),
    monitor_id      TEXT    NOT NULL
                    REFERENCES stations(monitor_id)
                    ON DELETE RESTRICT
                    ON UPDATE CASCADE,
    start_date      DATE    NOT NULL
                    CHECK (start_date >= '1994-01-01'),      -- TBS was established in 1994
    end_date        DATE,                          -- NULL permitted: camera still deployed

    -- Sampling effort, computed by Postgres so it can never disagree with the dates
    trap_nights     INTEGER GENERATED ALWAYS AS (end_date - start_date) STORED,

    CHECK (end_date IS NULL OR end_date >= start_date),     -- can't retrieve before setting
    UNIQUE (camera_id, start_date)                          -- the same deployment can't be entered twice
);


-- camera_detections
-- Each video in which a mammal was identified; one video with two species = two rows.
CREATE TABLE camera_detections (
    detection_id          SERIAL  PRIMARY KEY,     -- surrogate key: video names repeat across memory cards

    deployment_id         INTEGER NOT NULL
                          REFERENCES deployments(deployment_id)
                          ON DELETE RESTRICT
                          ON UPDATE CASCADE,
    taxon_id              INTEGER NOT NULL
                          REFERENCES taxa(taxon_id)
                          ON DELETE RESTRICT
                          ON UPDATE CASCADE,
    identified_by         INTEGER                  -- NULL permitted: identifier not recorded
                          REFERENCES observers(observer_id)
                          ON DELETE RESTRICT
                          ON UPDATE CASCADE,

    video_id              TEXT    NOT NULL
                          CHECK (length(trim(video_id)) > 0),
    detection_date        DATE    NOT NULL
                          CHECK (detection_date >= '1994-01-01'),
    detection_time        TIME,                    -- NULL permitted: camera clock failed

    -- Date and time combined into one TIMESTAMP, computed by Postgres.
    -- Needed to measure the gap between videos (30-minute independence rule).
    detected_at           TIMESTAMP GENERATED ALWAYS AS (detection_date + detection_time) STORED,

    number_of_individuals INTEGER NOT NULL DEFAULT 1
                          CHECK (number_of_individuals >= 1),  -- at least one animal triggered the camera
    needs_review          BOOLEAN NOT NULL DEFAULT FALSE,     -- identifier flagged the video for a second look
    notes                 TEXT,

    UNIQUE (deployment_id, video_id, taxon_id)     -- one species logged once per video
);


-- ── Tables kept for future work (no real data yet; left empty) ──────────────

-- person: community members who take part in human activity events
CREATE TABLE person (
    person_id       SERIAL  PRIMARY KEY,
    name            TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    sex             TEXT    CHECK (sex IN ('male','female')),
    age             INTEGER CHECK (age BETWEEN 0 AND 120)
);

-- occurrences: direct sightings of a mammal by a researcher
CREATE TABLE occurrences (
    occurrence_id   SERIAL  PRIMARY KEY,
    taxon_id        INTEGER NOT NULL REFERENCES taxa(taxon_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    observer_id     INTEGER NOT NULL REFERENCES observers(observer_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    obs_date        DATE    NOT NULL CHECK (obs_date >= '1994-01-01'),
    obs_time        TIME,
    lat             DOUBLE PRECISION CHECK (lat BETWEEN -1.0 AND -0.3),
    long            DOUBLE PRECISION CHECK (long BETWEEN -76.6 AND -75.7),
    notes           TEXT,
    CHECK ((lat IS NULL) = (long IS NULL))         -- a coordinate is complete or absent
);

-- events: human activity occasions observed by a researcher
CREATE TABLE events (
    event_id        SERIAL  PRIMARY KEY,
    observer_id     INTEGER NOT NULL REFERENCES observers(observer_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    event_type      TEXT    NOT NULL
                    CHECK (event_type IN ('fishing','hunting','pets','sighting','pursuit')),
    event_date      DATE    NOT NULL CHECK (event_date >= '1994-01-01'),
    lat             DOUBLE PRECISION CHECK (lat BETWEEN -1.0 AND -0.3),
    long            DOUBLE PRECISION CHECK (long BETWEEN -76.6 AND -75.7),
    CHECK ((lat IS NULL) = (long IS NULL))
);

-- event_taxa: junction table, which taxa were involved in each event
CREATE TABLE event_taxa (
    event_id        INTEGER NOT NULL REFERENCES events(event_id)
                    ON DELETE CASCADE ON UPDATE CASCADE,   -- link means nothing without its event
    taxon_id        INTEGER NOT NULL REFERENCES taxa(taxon_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    outcome         TEXT    CHECK (outcome IN ('seen','pursued','killed')),
    PRIMARY KEY (event_id, taxon_id)
);

-- event_persons: junction table, which community members took part in each event
CREATE TABLE event_persons (
    event_id        INTEGER NOT NULL REFERENCES events(event_id)
                    ON DELETE CASCADE ON UPDATE CASCADE,
    person_id       INTEGER NOT NULL REFERENCES person(person_id)
                    ON DELETE RESTRICT ON UPDATE CASCADE,
    PRIMARY KEY (event_id, person_id)
);
