# Performance, Efficiency, Reliability & Availability Guide

**Project:** Phnom Penh Rental Market Intelligence  
**Last Updated:** 2026-12-17  

This document describes the practical steps implemented to keep the system **fast and light on resources** (Performance & Efficiency) and **safe against crashes, bad data, or downtime** (Reliability & Availability), plus a simple roadmap as the dataset grows.

---

## 1. Simple Project Targets (SLOs)

These are realistic targets for a 3-in-1 university project running on an Ubuntu VirtualBox VM (16 GB RAM) + Streamlit Community Cloud:

| Metric | Target | Notes |
| :--- | :--- | :--- |
| **Daily ETL runtime** | `< 5 minutes` (default 3 pages/target) | Includes polite `2s` delay between requests. |
| **Airflow task timeout** | `10–30 minutes` per task (`2h` per DAG run) | Prevents one stuck portal from blocking tomorrow's run. |
| **Dashboard filter response** | `< 1 second` on cached filters | Bounded `@st.cache_data` avoids recomputing WordCloud/CSV bytes. |
| **Dashboard availability** | Serves data even when PostgreSQL is down | Automatic fallback to tracked `data/powerbi/*.csv` snapshot. |
| **Recovery Point Objective (RPO)** | `<= 24 hours` | Daily `pg_dump` backups + HDFS Bronze snapshots (`dt=YYYY-MM-DD`). |
| **Recovery Time Objective (RTO)** | `< 15 minutes` | Restore from latest backup or VirtualBox snapshot. |
| **Data quality gate** | `0` duplicate hashes, `< 1%` missing critical fields, `0` sample rows, `0` PII | Enforced automatically by `sql/03_data_quality.sql` and recorded in `dw.dq_audit_log`. |

---

## 2. Performance & Efficiency (What Was Built)

| Layer | File | Improvement | Why It Helps |
| :--- | :--- | :--- | :--- |
| **Web Scraper** | `src/extract/scrape_portals.py` | Reuse a single `requests.Session()` with connection pooling instead of opening a new TCP/TLS connection per page. | Cuts TLS handshake overhead across multi-page scrapes. |
| **Web Scraper** | `src/extract/scrape_portals.py` | Cache `/robots.txt` per domain (`scheme://netloc`) in memory. | Khmer24 has 3 target URLs; `/robots.txt` is fetched once instead of 3 times per run. |
| **DB Connections** | `src/config.py`, `src/load/*`, `src/transform/quality_rules.py` | Centralized `create_db_engine()` with `pool_pre_ping=True`, explicit `connect_timeout`, and automatic `engine.dispose()` for internally created engines. | Stops idle connection leaks and avoids stale sockets. |
| **Staging Loader** | `src/load/load_staging.py` | Use `to_sql(..., method="multi", chunksize=500)`. | Sends batched multi-row `INSERT`s instead of 1 `INSERT` per row. |
| **Warehouse Loader** | `src/load/load_warehouse.py` | Batch dimension upserts (`executemany` with parameter lists) and replace `df.iterrows()` with `itertuples()` + pre-parsed dates. | Much fewer SQL round-trips and faster Python iteration as rows grow. |
| **Warehouse Loader** | `src/load/run_pipeline.py` | Reuse a single SQLAlchemy engine across staging, transform, warehouse load, DQ, and view refresh, then dispose it in `finally`. | Eliminates creating 5 separate engines in one pipeline run. |
| **PostgreSQL Indexes** | `sql/02_init_warehouse.sql`, `sql/04_reporting_views.sql` | B-tree indexes on all FK/filter columns plus unique indexes on all 3 materialized views (`vw_district_rent_summary`, `vw_property_type_summary`, `vw_student_budget_vs_supply`). | Keeps `JOIN`s, filters, and concurrent refreshes fast. |
| **Streamlit Dashboard** | `dashboard/app.py` | Cache WordCloud generation (`@st.cache_data(max_entries=16)`) with fixed `random_state=42`, cache CSV download byte encoding (`@st.cache_data(max_entries=8)`), and bound dataset cache (`ttl=300, max_entries=2`). | Stops regenerating an 800×400 WordCloud and re-serializing CSVs on every filter change; caps memory growth. |
| **Streamlit Dashboard** | `dashboard/app.py` | Switch violin plot from `points="all"` to `points="outliers"` when filtered rows `> 500`, and remove unnecessary initial DataFrame `.copy()`. | Keeps browser rendering smooth when the dataset grows to thousands of rows. |
| **Container Storage** | `docker-compose.yml` | Docker `json-file` log rotation (`max-size: 10m`, `max-file: 3`). | Prevents container logs from silently filling the Ubuntu VM disk. |

---

## 3. Reliability & Availability (What Was Built)

| Layer | File | Improvement | What Failure It Prevents |
| :--- | :--- | :--- | :--- |
| **Atomic CSV Writes** | `src/transform/quality_rules.py` | `safe_write_csv()` writes to a temp file in the same folder and atomically swaps via `os.replace()` (still falling back cleanly on Windows `PermissionError` if Excel locks the file). | Half-written/corrupted CSV breaking Streamlit or Power BI if a run crashes mid-write. |
| **Atomic Staging Reload** | `src/load/load_staging.py` | `TRUNCATE TABLE` and `to_sql(..., conn)` run inside one database transaction. | Empty staging table if the insert crashes partway through. |
| **Safe View Refresh** | `src/load/load_warehouse.py` | Uses `REFRESH MATERIALIZED VIEW CONCURRENTLY` (with savepoint/separate-transaction fallback to standard `REFRESH`, or recreating the view if missing). | Never leaves a broken `InFailedSqlTransaction`; avoids blocking readers while views refresh. |
| **Safe Schema Check** | `src/load/load_warehouse.py` | Checks `information_schema.columns` before running `ALTER TABLE ADD COLUMN`. | Prevents `permission denied` errors when `etl_writer` (non-owner) runs against an already-migrated schema. |
| **HTTP Retries** | `src/extract/scrape_portals.py`, `src/load/hdfs_client.py` | Retry transient HTTP `429/500/502/503/504` and connection errors with exponential backoff (respecting `Retry-After` on the scraper). | One brief network blip failing the whole daily scrape or WebHDFS upload. |
| **Data Lake Startup & Names** | `scripts/setup_ubuntu_hadoop_hive.sh`, `src/load/load_hive.py` | Pins Java 8 for Hive 3.1.3 (via `hive-env.sh`), falls back from `downloads.apache.org` to `archive.apache.org`, polls port `10000` instead of a blind `sleep 8`, and renders custom `HIVE_DATABASE` / `HDFS_BASE_DIR` dynamically. | Bootstrap failures, missing Apache mirrors, and Java 11 / Hive 3.1.3 `URLClassLoader` crashes. |
| **Docker Healthchecks** | `docker-compose.yml` | Added healthchecks for `airflow-webserver` (`/health`) and `airflow-scheduler` (`airflow jobs check`), matching existing `postgres` `pg_isready` check. | Lets `docker compose ps` immediately report unhealthy services before a demo. |
| **Airflow Guardrails** | `dags/phnom_penh_etl_dag.py` | Added per-task `execution_timeout`, `dagrun_timeout=2h`, exponential retry backoff, configurable `AIRFLOW_EMAIL_ON_FAILURE` (default `false`), and `on_failure_callback` (structured log + optional `ALERT_WEBHOOK_URL`). | Hung jobs stalling future runs (`max_active_runs=1`) and noisy SMTP errors. |
| **Dashboard Edge Cases** | `dashboard/app.py`, `dashboard/theme.py`, `dashboard/data_loader.py` | Guards single-price slider (`lo == hi`), empty `reliable` (`MIN_SAMPLE`) district gap chart, empty heatmap/map/grouped bars, KDE `LinAlgError`, constant-area OLS, broken external image `onerror`, and falls back from PostgreSQL to `data/powerbi/*.csv`. | Runtime exceptions during live lecturer grading when filters are narrow or PostgreSQL is offline. |
| **Service & Backup Scripts** | `scripts/manage_ubuntu_services.sh`, `scripts/backup_warehouse.py`, `scripts/test_ubuntu_connections.py` | One-command `start/stop/restart/status` for HDFS/YARN/Hive, compressed `pg_dump` with retention (`--keep 7`), and scheduler/metadatabase health check verification. | Manual mistakes after VM reboot or lost data. |

---

## 4. Auto-Start on Ubuntu VM Reboot

Right now, Docker containers have `restart: unless-stopped`, and Hadoop/Hive can be managed with `./scripts/manage_ubuntu_services.sh`. If you want Hadoop and Hive to start **automatically** every time the Ubuntu VM boots, install a `systemd` service on Ubuntu Server:

```bash
sudo tee /etc/systemd/system/phnom-penh-datalake.service > /dev/null <<EOF
[Unit]
Description=Phnom Penh Hadoop HDFS, YARN & Apache Hive
After=network-online.target ssh.service
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
User=${USER}
WorkingDirectory=$(pwd)
ExecStart=$(pwd)/scripts/manage_ubuntu_services.sh start
ExecStop=$(pwd)/scripts/manage_ubuntu_services.sh stop

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now phnom-penh-datalake.service
```

---

## 5. Future Scaling Roadmap (When Data Grows)

When the project moves from ~`132` rows to **`10,000+` or `100,000+` rows**, consider these next upgrades (not needed yet to keep the codebase simple):

1. **HDFS Silver/Gold in Apache Parquet:** Replace CSV in Silver/Gold with Snappy-compressed Parquet for much smaller files and faster HiveQL queries.
2. **PostgreSQL incremental export:** Export `data/powerbi/` directly from PostgreSQL `mart.vw_rental_listings` if you want historical multi-day accumulation instead of a single batch CSV.
3. **Database connection pooling / `st.connection`:** If many users view the live PostgreSQL-backed Streamlit app at once, switch from per-call engines to a cached connection pool (`@st.cache_resource` or `st.connection`).
4. **PostgreSQL Hive Metastore:** Replace embedded Derby (`hive_metastore_db`) with a PostgreSQL metastore database so multiple Hive clients/sessions can query concurrently.
5. **Lazy tab rendering / `@st.fragment` in Streamlit:** If the dashboard adds heavy live models (e.g., running `run_sda_tests` interactively), wrap heavy tabs in `@st.fragment` or dynamic tab gating so hidden tabs do not recompute on every click.
6. **Scrape health alerting:** Add a warning if any active portal drops by `> 70%` compared to the previous run so DOM changes are caught the same day.
