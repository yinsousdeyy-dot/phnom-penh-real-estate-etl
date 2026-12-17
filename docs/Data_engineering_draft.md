# Data Engineering Project Management & Execution Plan
**Project:** Phnom Penh Real Estate & Rental Market ETL Pipeline  
**Course:** Data Engineering (CADT)  
**Methodology:** Agile Scrum using Jira Board (Project Key: `PPDE`)  
**Timeline:** 2 Sprints (Recommended: 2 Weeks per Sprint, 4 Weeks Total)

---

## 1. End-to-End Architecture Overview

Our pipeline combines a **Hadoop Data Lake (HDFS + YARN)** running on **Ubuntu Server (VirtualBox)** with a **PostgreSQL Star Schema Data Warehouse**, automated daily by **Apache Airflow**, and served to **Power BI & Streamlit**.

```mermaid
flowchart LR
    A["Sources (Soeurn Tola)\nLive Portals + Student Survey"] --> B["Raw Data Lake (Ann Pengny)\nHadoop HDFS Bronze Zone"]
    B --> C["Transform & YARN (Yin Sousdey + Ann Pengny)\nClean, KHR-to-USD, 14 Khans, YARN Job"]
    C --> D["Warehouse & DQ Gate (Thy Sereythi)\nPostgreSQL Staging -> DW Star Schema -> SQL DQ"]
    D --> E["Data Mart & Serving (Thy Sereythi)\nPostgreSQL mart.* + Power BI CSVs + Streamlit"]
    F["Orchestration & Hosting (Pa Borey)\nVirtualBox + Ubuntu Server + Docker + Airflow"] -.-> A
    F -.-> B
    F -.-> C
    F -.-> D
    F -.-> E
```

---

## 2. Team Structure & Smart Role Improvements

Each member has a clear primary ownership area plus **smart Data Engineering upgrades** based on real gaps found in our current codebase.

### 1) Yin Sousdey — Scrum Master, Team Leader & Transform/QA Lead
- **Primary Ownership:** Jira Scrum board, sprint planning, daily check-ins, Git/PR code reviews, architecture documentation, and the Transformation layer (`src/transform/clean_merge.py`, `src/transform/quality_rules.py`, `src/config.py`).
- **Smart Improvements & Tasks:**
  - **Fix Real Classification Bug:** In `src/transform/clean_merge.py`, `standardize_property_type()` checks `"house"` before `"shop"`, so `"Shophouse"` is wrongly saved as `"Borey/House"`. Fix the order and add a pytest case.
  - **Improve Price & Khmer Amenity Rules:** Protect `parse_price_to_usd()` against stray USD sale prices (`>= 50,000` being divided by `4,050` as KHR) and add Khmer keyword matching (e.g., `"ម៉ាសុិនត្រជាក់"` -> `has_aircon = True`) so real Khmer24 listings are not marked `False`.
  - **Test & Repo Governance:** Enforce Pull Request reviews (`feature/PPDE-XX-...` -> `dev` -> `main`), expand `tests/test_transforms.py` (`pytest`), update `architecture_diagram.png` to include VirtualBox + Ubuntu Server + HDFS/YARN, and coordinate integration handoffs across all 5 members.

### 2) Soeurn Tola — Sources Handler (Primary Survey + Secondary Scraping)
- **Primary Ownership:** Secondary live web scraping (`src/extract/scrape_portals.py`) and Primary CADT student housing survey (`src/extract/load_survey.py`).
- **Smart Improvements & Tasks:**
  - **Strict Real-Data Policy (Zero Sample Leakage):** Keep `generate_sample_data.py` isolated to `tests/` only. Guarantee production secondary runs strictly use `SCRAPE_MODE=live` and never fall back to synthetic data.
  - **Fix Khmer24 "For Sale" Leakage:** Add a filter inside `_parse_khmer24()` to drop `"for sale"`, `"sale"`, and Khmer `"លក់"` posts that slip into Khmer24 rental pages.
  - **Fix IPS Cambodia & 14-Khan Coverage:** Debug why **IPS Cambodia** returned `0` rows in the last snapshot (verify HTML selectors/headers) and tune `SCRAPE_MAX_PAGES` so all **14 Phnom Penh Khans** (including Prek Pnov) have live records.
  - **Primary Survey + Privacy Gate:** Launch and collect real CADT Google Form responses, verify `normalize_survey_headers()` auto-maps all questions, and prove `strip_survey_pii()` removes names, student IDs, emails, phone numbers, and Telegram IDs *before* saving to disk/HDFS.
  - **Source Health Check Script:** Add a quick pre-check script that tests HTTP status and HTML card counts on all 3 portals so layout changes are caught early.

### 3) Pa Borey — Pipeline Runner, Orchestration & Ubuntu Server Hosting
- **Hardware Advantage:** **32 GB RAM, Intel Core i7 CPU, NVIDIA GPU** — ideal as the team's central server host.
- **Primary Ownership:** VirtualBox VM setup, Ubuntu Server administration, Docker + Apache Airflow orchestration (`docker-compose.yml`, `Dockerfile.airflow`, `dags/phnom_penh_etl_dag.py`, `src/load/run_pipeline.py`).
- **Smart Improvements & Tasks:**
  - **Smart VM Resource Allocation:** Provision Ubuntu Server 22.04/24.04 LTS in VirtualBox with **16 GB RAM, 4–6 vCPUs, 60–80 GB disk** (leaves 16 GB free for Windows). *Optional bonus:* With 32 GB RAM, he can even run a **2-node Hadoop cluster** (Master 10 GB + Worker 6 GB) for extra course credit.
  - **Team Access & Port Forwarding:** Configure VirtualBox Bridged Networking (or NAT Port Forwarding + SSH keys) so teammates can reach SSH (`22`), Hadoop NameNode UI (`9870`), YARN UI (`8088`), Airflow UI (`8080`), PostgreSQL (`5432`), and Streamlit (`8501`).
  - **Upgrade Airflow DAG (`phnom_penh_etl_dag.py`):** Extend the 3 TaskGroups to wire in Ann Pengny's HDFS/YARN tasks and Soeurn Tola's optional Primary Survey branch, with automatic retries (`retries=2`), execution timeouts, and failure logging.
  - **Safety Snapshots & Secrets:** Run `scripts/setup_env.py` for clean `.env` secrets and take **VirtualBox Snapshots** at each milestone (`01-ubuntu-base`, `02-hadoop-ok`, `03-demo-ready`) for instant recovery before class presentation.
  - **Smart GPU / Powerhouse Bonus (Stretch Goal):** Use his strong CPU/GPU to test headless scraping for **Harbor Property** (JavaScript SPA) or run lightweight Khmer-to-English text enrichment on listing titles/amenities if time permits.

### 4) Ann Pengny — Raw Data Lake Engineer (Hadoop HDFS & YARN)
- **Primary Ownership:** Hadoop installation, HDFS Raw & Processed Data Lake zones, and YARN job execution on Pa Borey's Ubuntu Server.
- **Smart Improvements & Tasks:**
  - **Install & Verify Hadoop Stack:** Configure OpenJDK 11, passwordless SSH, `core-site.xml`, `hdfs-site.xml`, `yarn-site.xml`, and `mapred-site.xml`. Confirm live NameNode UI (`:9870`) and YARN ResourceManager UI (`:8088`).
  - **Medallion HDFS Folder Layout:** Design clear partitioned zones inside HDFS:
    - `/phnom_penh/bronze/web/dt=YYYY-MM-DD/web_listings.csv` (raw untouched scrapes)
    - `/phnom_penh/bronze/survey/dt=YYYY-MM-DD/student_survey.csv` (PII-stripped survey)
    - `/phnom_penh/silver/dt=YYYY-MM-DD/clean_rental_listings.csv` (cleaned data)
    - `/phnom_penh/gold/yarn_summary/dt=YYYY-MM-DD/` (YARN aggregated output)
  - **Python-to-HDFS Connector (`src/load/hdfs_client.py`):** Build a reusable helper (using `hdfs dfs` CLI or WebHDFS REST API) so the ETL pipeline and Airflow automatically push raw snapshots to HDFS and archive cleaned files.
  - **Run a Real YARN Processing Job:** Create a **Hadoop Streaming (Python MapReduce)** or **PySpark on YARN** job that calculates listing count and average rent per Khan directly from HDFS — proving YARN actively processes data (visible as `SUCCEEDED` in `:8088`), not just idle disk storage.
  - **Data Lake Governance:** Set HDFS permissions, run `hdfs fsck /phnom_penh` health checks, and document how Bronze snapshots support full replay/backfill.

### 5) Thy Sereythi — Database, Data Destination & Final Quality Gate Engineer
- **Primary Ownership:** PostgreSQL warehouse (`staging`, `dw`, `mart`), SQL scripts (`sql/00`–`sql/04`), Star Schema loader (`src/load/load_staging.py`, `src/load/load_warehouse.py`), Power BI CSV export (`src/load/export_powerbi.py`), and the final automated SQL Quality Gate (`sql/03_data_quality.sql`).
- **Smart Improvements & Tasks:**
  - **Fix Real RBAC Security Gap:** Currently `sql/00_init_roles.sql` creates `etl_writer` and `viz_reader` with hardcoded `change_me_*` passwords while `.env` generates random passwords, and Python code connects as `admin`. Sync role passwords properly, switch ETL loaders to **`etl_writer`**, and switch BI reporting reads (`mart.*`) to **`viz_reader`** so Least-Privilege RBAC is truly enforced.
  - **Fix Real Backfill Bug (`export_powerbi.py`):** Update `export_star_schema_files()` so when `batch_date` is provided, it reads the dated batch CSV first instead of always reading `clean_rental_listings_latest.csv`.
  - **Upgrade Final SQL Quality Gate (`sql/03_data_quality.sql`):** Keep all 4 pillars (Completeness `<1%`, Uniqueness, Validity `$30–$10,000` & `10–1,500 sqm`, Consistency 14 Khans) and add:
    1. **Zero Sample Data Assertion:** Fail if any row contains `example.kh` or synthetic test markers.
    2. **Zero PII Leakage Assertion:** Fail if phone or email regex matches `listing_title` or `amenities_text`.
    3. **Audit History Table (`dw.dq_audit_log`):** Record every quality gate pass/fail with timestamp, batch date, row count, and outlier count for lecturer proof.
  - **Query Performance & Serving Verification:** Verify B-tree indexes with `EXPLAIN ANALYZE`, refresh all 3 materialized views in `mart.*`, and verify clean CSV handoff in `data/powerbi/` for Power BI and Streamlit.

---

## 3. Recommended Jira Board Configuration

- **Project Name:** Phnom Penh Real Estate ETL (`PPDE`)
- **Template:** Scrum Board
- **Workflow Columns:** `To Do` -> `In Progress` -> `In Review (PR)` -> `QA / Testing` -> `Done`
- **Estimation Unit:** Story Points (`1` = ~1–2 hrs, `2` = half day, `3` = 1 day, `5` = 2–3 days, `8` = major build)
- **Epics:**
  - `EPIC-1`: Hosting, Ubuntu Server & Airflow Orchestration (Pa Borey)
  - `EPIC-2`: Primary & Secondary Data Extraction (Soeurn Tola)
  - `EPIC-3`: Hadoop HDFS & YARN Data Lake (Ann Pengny)
  - `EPIC-4`: Cleaning, Star Schema Warehouse & Quality Gate (Yin Sousdey & Thy Sereythi)
  - `EPIC-5`: Testing, Documentation & Final Demo (All Members)

### Definition of Done (DoD) for Every Jira Ticket
1. Code or SQL is pushed to a feature branch (`feature/PPDE-XX-short-name`) and reviewed via Pull Request by **Yin Sousdey**.
2. Automated tests (`python -m pytest -q`) pass with zero errors.
3. Evidence is attached to the Jira ticket (terminal output, SQL result, HDFS listing, or UI screenshot).
4. Zero credentials (`.env`), zero PII, and zero sample data are committed into production datasets.

---

## 4. Two-Sprint Plan (Jira Backlog)

### Sprint 1: Infrastructure, Raw Data Lake & Core Ingestion Foundation (Weeks 1–2)
**Sprint Goal:** Set up Ubuntu Server on VirtualBox, launch Hadoop HDFS + PostgreSQL + Airflow, ingest verified real Secondary + Primary data (zero sample data, zero PII), store untouched Bronze snapshots in HDFS, and validate the base Star Schema load.

| Ticket ID | Epic | Task / User Story | Assignee | Priority | Pts | Acceptance Criteria (Done When...) |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `PPDE-1` | EPIC-5 | Create Jira Scrum board, Epics, Git branch rules, and team workflow guide | Yin Sousdey | Highest | 2 | Jira board live with columns, Epics, Sprint 1 active; teammates added and branch rules shared. |
| `PPDE-2` | EPIC-1 | Install VirtualBox & provision Ubuntu Server VM (16 GB RAM, 4–6 vCPU, 60 GB disk) | Pa Borey | Highest | 5 | Ubuntu Server boots smoothly; SSH works from Windows host; `01-ubuntu-base` snapshot saved. |
| `PPDE-3` | EPIC-1 | Configure VM networking, port forwarding (`22`, `5432`, `8080`, `8088`, `9870`, `8501`), Docker & `.env` | Pa Borey | Highest | 3 | All teammates can verify SSH/UI access; `scripts/setup_env.py` generates real `.env` keys. |
| `PPDE-4` | EPIC-3 | Install Java (OpenJDK 11) + Apache Hadoop (HDFS & YARN) on Ubuntu Server | Ann Pengny | Highest | 5 | `start-dfs.sh` & `start-yarn.sh` succeed; NameNode (`:9870`) & YARN (`:8088`) UIs accessible. |
| `PPDE-5` | EPIC-3 | Create Medallion HDFS directory structure (`/phnom_penh/bronze`, `/silver`, `/gold`) & permissions | Ann Pengny | High | 2 | Directories exist in `hdfs dfs -ls -R /phnom_penh`; read/write test passes from ETL user. |
| `PPDE-6` | EPIC-2 | Audit & run live secondary scraping (`Khmer24`, `Realestate.com.kh`, `IPS Cambodia`) with strict `live` mode | Soeurn Tola | Highest | 3 | Raw CSV created in `data/raw/YYYY-MM-DD/web_listings.csv`; `validate_raw_extract` passes; 0 sample rows. |
| `PPDE-7` | EPIC-2 | Design & launch CADT Student Housing Google Form survey (Primary Source) & test PII stripping | Soeurn Tola | High | 3 | Real student responses collected; `load_survey.py` strips all PII columns and maps headers cleanly. |
| `PPDE-8` | EPIC-4 | Initialize PostgreSQL schemas (`staging`, `dw`, `mart`) & verify Star Schema tables (`sql/00`–`02`) | Thy Sereythi | Highest | 3 | All 4 `dim_*` tables, `fact_rental_listings`, and `staging.stg_*` tables created; 14 Khans seeded. |
| `PPDE-9` | EPIC-4 | Validate local-to-staging & staging-to-warehouse pipeline run (`load_staging.py` + `load_warehouse.py`) | Thy Sereythi | High | 3 | Real scraped batch loads idempotently (re-running same batch adds 0 duplicate rows via `listing_hash`). |
| `PPDE-10` | EPIC-4 | Review transform rules (`clean_merge.py` & `quality_rules.py`) & run baseline `pytest` suite | Yin Sousdey | High | 3 | All existing unit tests pass; bug list logged into Sprint 2 (`Shophouse`, Khmer24 sale rows, RBAC, backfill). |
| `PPDE-11` | EPIC-3 | Build Python HDFS client helper (`src/load/hdfs_client.py`) to upload raw CSV snapshots to HDFS Bronze | Ann Pengny | High | 5 | Running helper pushes `web_listings.csv` & `student_survey.csv` to HDFS and verifies file size. |
| `PPDE-12` | EPIC-1 | Deploy Apache Airflow containers on Ubuntu Server & trigger baseline `phnom_penh_real_estate_etl_dag` | Pa Borey | High | 5 | Airflow UI (`:8080`) runs green for all 3 TaskGroups on real live data; `02-hadoop-airflow-ok` snapshot saved. |

**Sprint 1 Total:** **42 Story Points** (Yin Sousdey: 5 + reviews/Scrum, Soeurn Tola: 6, Pa Borey: 13, Ann Pengny: 12, Thy Sereythi: 6)  
*Note: Pa Borey and Ann Pengny carry heavier setup work in Sprint 1 because infrastructure must come online first; Yin Sousdey, Soeurn Tola, and Thy Sereythi pick up heavier engineering depth in Sprint 2.*

---

### Sprint 2: Full Automation, YARN Processing, Bug Fixes, Strict Quality Gate & Demo (Weeks 3–4)
**Sprint Goal:** Fix all known data & security bugs, run real YARN processing on HDFS, integrate Primary Survey + Secondary Live data cleanly under Airflow, enforce RBAC + upgraded SQL Quality Gates, and deliver a polished Data Engineering presentation.

| Ticket ID | Epic | Task / User Story | Assignee | Priority | Pts | Acceptance Criteria (Done When...) |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `PPDE-13` | EPIC-4 | Fix `"Shophouse"` misclassification bug & add Khmer amenity keywords in `src/transform/clean_merge.py` | Yin Sousdey | Highest | 3 | `"Shophouse"` maps to `"Shophouse"` (not `"Borey/House"`); Khmer aircon/WiFi keywords detected; pytest added. |
| `PPDE-14` | EPIC-2 | Filter out `"For Sale"` / `"លក់"` listings in Khmer24 parser & guard KHR conversion edge cases | Soeurn Tola | Highest | 3 | 0 sale listings remain in rental output; unit tests verify Khmer/English sale posts are rejected. |
| `PPDE-15` | EPIC-2 | Fix IPS Cambodia parser (`0` rows issue) & tune page depth to cover all 14 Phnom Penh Khans | Soeurn Tola | High | 5 | IPS Cambodia returns valid rental cards (or documented robots/DOM evidence); Prek Pnov & 14 Khans covered. |
| `PPDE-16` | EPIC-2 | Integrate real Phase 2 Primary Student Survey into pipeline (`load_survey.py` + `align_and_merge_sources`) | Soeurn Tola | Medium | 3 | Survey rows tagged `Primary Survey` flow cleanly alongside `Secondary Web Scrape` with 0 PII and 0 sample rows. |
| `PPDE-17` | EPIC-3 | Write & run Hadoop Streaming (Python MapReduce) or PySpark-on-YARN job summarizing rent/supply per Khan | Ann Pengny | Highest | 5 | Job finishes `SUCCEEDED` in YARN UI (`:8088`); output written to `/phnom_penh/gold/yarn_summary/dt=...`. |
| `PPDE-18` | EPIC-3 | Archive Silver cleaned CSVs to HDFS, run `hdfs fsck` health check & document Data Lake retention/replay guide | Ann Pengny | Medium | 3 | Cleaned batch archived in `/phnom_penh/silver/`; `fsck` reports `HEALTHY`; replay procedure documented. |
| `PPDE-19` | EPIC-4 | Enforce real PostgreSQL RBAC: sync `.env` passwords, run ETL as `etl_writer` and BI reads as `viz_reader` | Thy Sereythi | Highest | 5 | `etl_writer` runs staging/dw loads; `viz_reader` reads `mart.*` and is denied `SELECT` on `staging.*` & `dw.*`. |
| `PPDE-20` | EPIC-4 | Upgrade Final SQL Quality Gate (`sql/03_data_quality.sql`) + add `dw.dq_audit_log` audit table | Thy Sereythi | Highest | 5 | Checks 4 pillars + 0 sample URLs + 0 PII patterns; logs every pass/fail run into `dw.dq_audit_log`. |
| `PPDE-21` | EPIC-4 | Fix `export_powerbi.py` batch-date backfill priority, refresh `mart.*` views & benchmark indexes (`EXPLAIN ANALYZE`) | Thy Sereythi | High | 3 | Dated backfill reads correct batch CSV; all 3 `mart.vw_*` views refreshed; Power BI & Streamlit verified. |
| `PPDE-22` | EPIC-1 | Update Airflow DAG (`phnom_penh_etl_dag.py`) to orchestrate Scrape -> HDFS Bronze -> Transform/YARN -> Warehouse -> DQ -> Export | Pa Borey | Highest | 5 | Full automated DAG runs end-to-end with green status, retries tested, and logs verified in Airflow UI. |
| `PPDE-23` | EPIC-1 | Configure automated daily schedule (`0 2 * * *`), failure alerts, monitoring checks & final `03-demo-ready` VM snapshot | Pa Borey | High | 3 | Scheduled run completes unattended; rollback VM snapshot saved and tested before presentation. |
| `PPDE-24` | EPIC-5 | Expand `tests/test_transforms.py`, update `architecture_diagram.png` & run full team dry-run demo | Yin Sousdey | Highest | 5 | `pytest -q` 100% passing; updated architecture diagram + slide deck + live demo script ready for lecturers. |

**Sprint 2 Total:** **48 Story Points** (Yin Sousdey: 8 + PR reviews/Scrum, Soeurn Tola: 11, Pa Borey: 8, Ann Pengny: 8, Thy Sereythi: 13)

---

## 5. Smart Weekly Workflow (How the Team Works Together Smoothly)

1. **Daily 10-Minute Standup (Yin Sousdey leads):**
   - What ticket did you move on Jira yesterday?
   - What ticket are you working on today?
   - Are you blocked by another teammate's environment or schema?
2. **Handoff Contracts (Avoid Waiting on Each Other):**
   - **Tola -> Pengny:** Raw CSV must always match `REQUIRED_RAW_COLUMNS` before pushing to HDFS Bronze.
   - **Pengny -> Sousdey:** HDFS Bronze/Silver file paths always use `dt=YYYY-MM-DD` format.
   - **Sousdey -> Sereythi:** Cleaned DataFrame always guarantees 14 official Khans, non-null `listing_hash`, and valid bounds (`$30–$10,000`, `10–1,500 sqm`).
   - **Everyone -> Bory:** All new Python/SQL scripts must be runnable via CLI (`python -m ...`) so Airflow can call them cleanly without manual steps.
3. **Demo Day Live Proof Checklist (For Data Engineering Lecturers):**
   - **Pa Borey:** Shows VirtualBox Ubuntu Server specs, Airflow DAG graph (`:8080`) all green.
   - **Soeurn Tola:** Shows live scraper log (`robots.txt` + `2s` delay + real Khmer24/Realestate/IPS rows + PII-stripped survey).
   - **Ann Pengny:** Shows Hadoop NameNode UI (`:9870`), `hdfs dfs -ls -R /phnom_penh`, and YARN ResourceManager UI (`:8088`) with `SUCCEEDED` job.
   - **Thy Sereythi:** Runs `psql` showing Star Schema row counts, `dw.dq_audit_log` passing, `viz_reader` blocked from `staging.*` (RBAC proof), and refreshed `mart.*` views.
   - **Yin Sousdey:** Presents the overall architecture, Jira Sprint 1 & Sprint 2 burndown/completion board, `pytest` green pass, and final Streamlit/Power BI output.
