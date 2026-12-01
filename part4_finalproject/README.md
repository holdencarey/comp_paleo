# Final Project — Tiputini Camera-Trap Mammals

**Author:** Holden Carey, Computational Paleobiology, UT Austin, Fall 2026

**Question:** What terrestrial mammals use the Tiputini Biodiversity Station (TBS) camera grid, did six weeks of sampling capture the community, and how does the 2026 data compare to Blake and Loiselle's data from 2014-2017?

**Future questions and avenues to explore:** What is the frequency, type, and path of human "excursions" at TBS and surrounding areas? What mammals (beyond terrestrial ones) are sighted during excursions? How are people interacting with said mammals during and post-excursion (e.g., hunting, eating, viewing, capturing, playing, etc)?

**Data:** Camera trap images from 20 stations at TBS, Ecuador,
June 7 – July 17, 2026 (see `references.bib`).

## Rebuild everything

```bash
cd part4_finalproject
python3 -m venv .venv                 # first time only
source .venv/bin/activate
pip install -r requirements.txt       # first time only
cp config.example.py config.py        # first time only; never commit config.py
bash scripts/build_database.sh        # raw CSVs -> PostgreSQL database tiputini_final
python analysis.py                    # database -> figures/ and tables/
quarto render final_report.qmd        # -> final_report.html
```

## Files

| Path | What it is |
|---|---|
| `data/raw/` | Raw field files, never edited |
| `data/processed/` | Cleaned copies made by the build script (not committed) |
| `scripts/build_database.sh` | Shell script: validate → clean → create DB → build tables → load → report |
| `scripts/load_tiputini.py` | Python loader called by the shell script (taxonomy cleaning + inserts) |
| `sql/schema.sql` | Table definitions (PostgreSQL) |
| `analysis.py` | Loads the data from PostgreSQL and makes the figures and species table |
| `figures/`, `tables/` | Output of `analysis.py` |
| `config.example.py` | Template for `config.py` (database connection, no password) |
| `references.bib` | Data sources and literature |
| `final_report.qmd` | The report |

## Database design

Core tables used in the analysis:

```mermaid
erDiagram
    STATIONS ||--o{ DEPLOYMENTS : "hosts"
    DEPLOYMENTS ||--o{ CAMERA_DETECTIONS : "records"
    TAXA ||--o{ CAMERA_DETECTIONS : "identified as"
    OBSERVERS |o--o{ CAMERA_DETECTIONS : "identifies"

    STATIONS {
        text monitor_id PK
        double lat
        double long
        double utm_x
        double utm_y
    }
    DEPLOYMENTS {
        int deployment_id PK
        text camera_id UK
        text monitor_id FK
        date start_date UK
        date end_date
        int trap_nights
    }
    CAMERA_DETECTIONS {
        int detection_id PK
        int deployment_id FK
        int taxon_id FK
        int identified_by FK
        text video_id
        date detection_date
        time detection_time
        timestamp detected_at
        int number_of_individuals
        bool needs_review
        text notes
    }
    TAXA {
        int taxon_id PK
        text scientific_name UK
        text taxonomic_rank
        text common_name
    }
    OBSERVERS {
        int observer_id PK
        text name
        text affiliation
    }
```

Tables kept in the schema for future work (empty for now: no human-activity or
direct-sighting data yet):

```mermaid
erDiagram
    TAXA ||--o{ OCCURRENCES : "sighted as"
    OBSERVERS ||--o{ OCCURRENCES : "records"
    OBSERVERS ||--o{ EVENTS : "records"
    EVENTS ||--o{ EVENT_TAXA : "involves"
    TAXA ||--o{ EVENT_TAXA : "involved in"
    EVENTS ||--o{ EVENT_PERSONS : "includes"
    PERSON ||--o{ EVENT_PERSONS : "takes part in"
```
