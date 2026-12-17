# System Maintenance Guide

**Project:** Phnom Penh Rental Market Intelligence (3-in-1: Data Engineering, Data Visualization, Statistical Data Analysis)  
**Maintainer Team:** CADT DS-G2  
**Last Updated:** 2026-12-17  

This guide explains how to keep the code, database, Airflow pipeline, Ubuntu Server (Hadoop + Hive), and Streamlit dashboard clean, safe, and running smoothly. It is written in simple English so every teammate can follow it without guesswork.

Related docs:
- [Performance & Reliability Guide](./PERFORMANCE_AND_RELIABILITY.md)
- [User Request & Decision Log](./USER_REQUEST_LOG.md)
- [Data Engineering Plan](./Data_engineering_draft.md)
- [Data Visualization Plan](./Data_visualization.md)
- [Statistical Data Analysis Plan](./Statistical_data_analysis.md)

---

## 1. Repository Map (Where Everything Lives)

| Folder / File | Purpose |
| :--- | :--- |
| `src/extract/` | Live portal scraper (`scrape_portals.py`), primary survey loader (`load_survey.py`), and **test-only** sample data generator (`generate_sample_data.py`). |
| `src/transform/` | Cleaning & standardization (`clean_merge.py`), deduplication / imputation / outlier flags (`quality_rules.py`), and YARN MapReduce mapper/reducer (`yarn_district_summary.py`). |
| `src/load/` | PostgreSQL staging/warehouse loaders, HDFS/YARN client (`hdfs_client.py`), Apache Hive registrar (`load_hive.py`), Power BI CSV exporter (`export_powerbi.py`), and CLI runner (`run_pipeline.py`). |
| `src/analysis/` | Modular Statistical Data Analysis test runner (`run_sda_tests.py`). |
| `src/config.py` | Shared settings, 14 official Phnom Penh Khans, and SQLAlchemy DB URL/engine helpers. |
| `sql/` | PostgreSQL initialization, RBAC roles, Star Schema (`dw`), DQ gate (`03_data_quality.sql`), reporting views (`mart`), and Apache Hive DDL (`05_hive_datalake.hql`). |
| `dags/` | Apache Airflow daily DAG (`phnom_penh_etl_dag.py`). |
| `dashboard/` | Streamlit BI app (`app.py`), data loader (`data_loader.py`), theme (`theme.py`), and stats helpers (`stats_analysis.py`). |
| `scripts/` | Local `.env` setup (`setup_env.py`), RBAC password sync (`sync_pg_roles.py`), warehouse backup (`backup_warehouse.py`), Ubuntu bootstrap (`setup_ubuntu_hadoop_hive.sh`), Ubuntu service helper (`manage_ubuntu_services.sh`), and connectivity test (`test_ubuntu_connections.py`). |
| `data/powerbi/` | Tracked Star Schema CSV snapshot used by Power BI Desktop and Streamlit Community Cloud fallback. |
| `data/raw/` & `data/processed/` | Local run outputs (gitignored — never commit raw scrapes or intermediate files). |
| `tests/` | Automated `pytest` suite (`test_transforms.py`, `test_hadoop_hive.py`, `test_sda_runner.py`). |
| `docs/` | Team plans, maintenance guides, and `USER_REQUEST_LOG.md`. |
| `.github/workflows/ci.yml` | Runs `pytest` and Python syntax checks automatically on every push and Pull Request. |

---

## 2. Git & Code Hygiene Rules

1. **Always commit complete features.** Never push Python code without the matching SQL/HQL files, DAG changes, env keys, and tests it needs to run.
2. **Use feature branches and clear commit messages.**
   - Branch format: `feature/PPDE-XX-short-name` or `fix/short-name`.
   - Commit format: short, professional, clear English (example: `Fix shophouse classification and add unit test`).
3. **Never commit secrets, PII, or fake data into production files.**
   - Keep `.env` and `.streamlit/secrets.toml` local (already in `.gitignore`).
   - Use `.env.example` as the safe template when adding new settings.
   - Keep `src/extract/generate_sample_data.py` strictly for `tests/` (never production runs).
4. **Keep `LF` line endings for scripts and code.** `.gitattributes` enforces `LF` on `.sh`, `.py`, `.sql`, `.hql`, `.yml`, and `.md` so files edited on Windows run cleanly on Ubuntu Server and Docker.
5. **Run checks before pushing:**
   ```powershell
   python -m pytest -q
   git status
   git diff
   ```

---

## 3. Environment Setup & Access Control (RBAC)

### First-Time Local Setup
```powershell
# 1. Create/update local .env with random passwords and Airflow keys
python scripts/setup_env.py

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Verify tests pass
python -m pytest -q
```

### Database Roles (Least-Privilege RBAC)
| Role | `.env` Keys | Allowed Access | Used By |
| :--- | :--- | :--- | :--- |
| `etl_admin` | `POSTGRES_USER`, `POSTGRES_PASSWORD` | Full owner (schema setup, backups, role sync) | Docker Postgres init, `sync_pg_roles.py`, `pg_dump` |
| `etl_writer` | `ETL_WRITER_USER`, `ETL_WRITER_PASSWORD` | Read/write `staging.*` and `dw.*`; owns/refreshes `mart.*` views | `load_staging.py`, `load_warehouse.py`, `quality_rules.py`, Airflow ETL |
| `viz_reader` | `VIZ_READER_USER`, `VIZ_READER_PASSWORD` | Read-only `SELECT` on `mart.*` only (blocked from `staging.*` and `dw.*`) | `dashboard/data_loader.py`, `run_sda_tests.py`, Power BI Desktop |

- **Fresh PostgreSQL container:** `sql/05_sync_roles.sh` automatically updates `etl_writer` and `viz_reader` passwords from `.env` and applies grants/ownership.
- **Already-running PostgreSQL container (or after rotating `.env` passwords):**
  ```powershell
  python scripts/sync_pg_roles.py
  ```
- **Verify RBAC works** (this command must fail with `permission denied`):
  ```bash
  docker exec -e PGPASSWORD="$VIZ_READER_PASSWORD" pp_realestate_postgres \
    psql -U viz_reader -d phnom_penh_realestate -c "SELECT COUNT(*) FROM staging.stg_web_listings;"
  ```

> **Security note for Hadoop & Hive (Ubuntu VM):** `dfs.permissions.enabled=false` and `hive.server2.authentication=NONE` are set **only for an isolated classroom/private LAN lab**. Never expose ports `9000`, `9864`, `9870`, `8088`, or `10000` to the public internet.

---

## 4. Ongoing Maintenance Routine

| Frequency | Time | What to Check | Command / Where to Look |
| :--- | :---: | :--- | :--- |
| **Daily** | 2 min | Confirm the `02:00` Airflow DAG run succeeded and logged a valid row count. | Airflow UI (`http://<host>:8080`) + check `dw.dq_audit_log`. |
| **Weekly** | 10–15 min | Check all services are healthy, inspect disk usage (`logs/`, `data/raw/`, HDFS), verify portal counts (Khmer24, Realestate, IPS) and all 14 Khans, and refresh the tracked snapshot for Streamlit Cloud. | `python scripts/test_ubuntu_connections.py` · `df -h` · `hdfs fsck /phnom_penh` |
| **Before Every Merge / PR** | 3 min | Run tests on a branch; verify no `.env`, no PII, no stray debug files, and update `docs/USER_REQUEST_LOG.md` if requirements changed. | `python -m pytest -q` · `git status` |
| **After Ubuntu VM Reboot** | 2 min | Restart HDFS, YARN, and HiveServer2; verify Docker containers restarted automatically; run connectivity test. | `./scripts/manage_ubuntu_services.sh start` · `docker compose ps` · `python scripts/test_ubuntu_connections.py` |
| **Before Class Demo / Big Edit** | 5–10 min | Take a **VirtualBox snapshot**, back up PostgreSQL, confirm Streamlit loads the latest snapshot, and keep a clean copy of `data/powerbi/`. | `python scripts/backup_warehouse.py` |

---

## 5. Common Operations

### Refresh Live Data (Without PostgreSQL)
```powershell
python -m src.load.run_pipeline --skip-db
```

### Refresh Live Data (Full Stack)
```powershell
# Respects ENABLE_HADOOP_HIVE in .env
python -m src.load.run_pipeline

# Force Hadoop/Hive OFF for a quick local DB run
python -m src.load.run_pipeline --without-hadoop-hive
```

### Run Statistical Data Analysis (SDA) Report
```powershell
python -m src.analysis.run_sda_tests --export
```

### Manage Ubuntu Hadoop + Hive Services
```bash
./scripts/manage_ubuntu_services.sh status
./scripts/manage_ubuntu_services.sh start
./scripts/manage_ubuntu_services.sh restart
./scripts/manage_ubuntu_services.sh stop
```
*(See [Performance & Reliability Guide](./PERFORMANCE_AND_RELIABILITY.md#auto-start-on-ubuntu-vm-reboot) for optional `systemd` auto-start setup.)*

### Back Up & Restore PostgreSQL
```powershell
# Create a compressed backup in data/backups/ and keep the newest 7 backups
python scripts/backup_warehouse.py

# Restore into the Docker PostgreSQL container (Linux/macOS/Ubuntu)
gunzip -c data/backups/phnom_penh_realestate_YYYYMMDD_HHMMSS.sql.gz | \
  docker exec -i pp_realestate_postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```

### Replay Historical Data from HDFS Bronze
If the PostgreSQL warehouse is ever wiped, you can copy a past raw snapshot from HDFS Bronze back into `data/raw/YYYY-MM-DD/web_listings.csv` and re-run without scraping:
```bash
hdfs dfs -get /phnom_penh/bronze/web/dt=YYYY-MM-DD/web_listings.csv data/raw/YYYY-MM-DD/
python -m src.load.run_pipeline --batch-date YYYY-MM-DD --skip-scrape
```

---

## 6. Troubleshooting Quick Table

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `docker compose up` fails on `.env` | Local `.env` does not exist yet. | Run `python scripts/setup_env.py`. |
| `password authentication failed for user etl_writer` or `viz_reader` | DB was initialized before `.env` passwords changed. | Run `python scripts/sync_pg_roles.py`. |
| `permission denied for relation ...` on `viz_reader` | Querying `dw.*` or `staging.*` directly, or view not created yet. | Query `mart.*` views only (e.g., `mart.vw_rental_listings`); re-run `sql/04_reporting_views.sql` and `python scripts/sync_pg_roles.py`. |
| `register_hive_datalake` fails inside Docker Airflow | `pyhive`/`impyla` or `beeline` not installed in the image. | Rebuild Airflow image with `docker compose up -d --build` (uses `requirements-airflow.txt`). |
| `run_yarn_summary_job` returns `SKIPPED_NO_LOCAL_HADOOP_CLI` | Docker Airflow container does not include local `hadoop` binaries. | Run the pipeline directly on Ubuntu Server for YARN MapReduce jobs. |
| HiveServer2 crashes with `URLClassLoader` error | Hive 3.1.3 launched under Java 11 instead of Java 8. | Ensure `JAVA_HOME` in `/opt/hive/conf/hive-env.sh` points to OpenJDK 8 (`setup_ubuntu_hadoop_hive.sh` configures this automatically). |
| `IPS Cambodia` returns `0` rows | Portal HTML changed or `robots.txt` blocks the URL. | Check scraper logs for HTTP status / `robots.txt` and inspect CSS selectors in `src/extract/scrape_portals.py`. |
| Airflow shows SMTP error on failure | `AIRFLOW_EMAIL_ON_FAILURE=true` without SMTP settings. | Leave `AIRFLOW_EMAIL_ON_FAILURE=false` (default) or set `ALERT_WEBHOOK_URL` for Slack/Discord/Teams webhook alerts. |
| `bad interpreter: /usr/bin/env: 'bash\r'` | Shell script saved with Windows CRLF endings. | Run `sed -i 's/\r$//' scripts/*.sh` and check `.gitattributes`. |

---

## 7. Known Open Follow-Ups (Data & External Sites)

These items require live internet access or team collection outside this offline code update:
1. **Refresh the tracked snapshot:** `data/powerbi/fact_rental_listings.csv` is from `2026-11-30` (132 rows, 13/14 Khans; `Prek Pnov` missing). Run `python -m src.load.run_pipeline --skip-db` (with internet) to refresh it.
2. **Debug IPS Cambodia live HTML:** Verify selectors in `src/extract/scrape_portals.py` against the live page and increase `SCRAPE_MAX_PAGES` if needed to capture `Prek Pnov`.
3. **Collect Phase-2 CADT Student Survey:** Once real Google Form responses are exported, load them with `src/extract/load_survey.py` (`generate_if_missing` now defaults safely to `False`).
