# Phnom Penh Rental Market Intelligence

Automated end-to-end data pipeline, Hadoop/Hive Data Lake, PostgreSQL Star Schema data warehouse, Statistical Data Analysis (SDA) runner, and executive Streamlit BI dashboard tracking residential rental pricing and supply across all 14 districts (Khans) of Phnom Penh.

Built as a 3-in-1 CADT project for **Data Engineering**, **Data Visualization**, and **Statistical Data Analysis**.

## Architecture

1. **Live Collection (`src/extract/`):** Polite, scheduled extraction from Khmer24, Realestate.com.kh, and IPS Cambodia (`robots.txt` respected & domain-cached, `requests.Session` connection pooling + retries, 2s rate limit, PII stripped, "For Sale" filtered). Also includes a PII-stripping loader for the Phase-2 CADT student survey (`load_survey.py`).
2. **Standardization & Quality (`src/transform/`):** Unified USD pricing (`4,050 KHR = $1`), 14-district normalization, property-type & Khmer amenity detection, deduplication, median/mode imputation, non-destructive IQR/Z-score outlier tagging, and atomic CSV output.
3. **Hadoop Data Lake & Hive (`src/load/hdfs_client.py`, `src/load/load_hive.py`, `sql/05_hive_datalake.hql`):** Optional Medallion layout on Ubuntu Server HDFS (`/phnom_penh/bronze`, `/silver`, `/gold`), Python Hadoop Streaming MapReduce job on YARN, and Hive external tables/partitions.
4. **Data Warehouse, RBAC & Orchestration (`sql/`, `src/load/`, `dags/`, `docker-compose.yml`):** PostgreSQL Star Schema (`staging`, `dw`, `mart`), least-privilege RBAC (`etl_writer` & `viz_reader`), automated SQL DQ gate + audit log (`dw.dq_audit_log`), Power BI CSV exports (`data/powerbi/`), and daily Apache Airflow orchestration (`0 2 * * *`).
5. **Dashboard & Statistical Analysis (`dashboard/`, `src/analysis/run_sda_tests.py`):** 5-tab Streamlit BI dashboard (`Overview`, `Districts`, `Pricing & Size`, `Map & Listings`, `Data & Export`) with automatic PostgreSQL → CSV fallback, plus a growth-adaptive SDA hypothesis test runner (`H1`–`H5`).

## Quick Start (Local)

```powershell
# 1. Generate local .env credentials & Airflow keys (see .env.example for reference)
python scripts/setup_env.py

# 2. Install dependencies & run tests
pip install -r requirements.txt
python -m pytest -q

# 3. Run live ETL & export Power BI CSV tables (no PostgreSQL required)
python -m src.load.run_pipeline --skip-db

# 4. Run Statistical Data Analysis report (optional)
python -m src.analysis.run_sda_tests --export

# 5. Launch Streamlit dashboard
streamlit run dashboard/app.py
```

## Full Stack (PostgreSQL + Apache Airflow)

```powershell
docker compose up -d --build

# Sync etl_writer / viz_reader passwords & grants from .env (safe to re-run anytime)
python scripts/sync_pg_roles.py
```

- **Airflow UI:** `http://localhost:8080`
- **Power BI Desktop:** Connect directly to PostgreSQL (`viz_reader` → `mart.*`, including `mart.vw_rental_listings`) or import the relational CSV files in `data/powerbi/`.

## Ubuntu Server (Hadoop HDFS + YARN + Apache Hive)

```bash
# First-time install on Ubuntu Server 22.04/24.04 LTS
chmod +x scripts/setup_ubuntu_hadoop_hive.sh scripts/manage_ubuntu_services.sh
./scripts/setup_ubuntu_hadoop_hive.sh

# Start / stop / check status after VM reboot
./scripts/manage_ubuntu_services.sh status

# Verify connectivity from your laptop or VM
python scripts/test_ubuntu_connections.py --host <UBUNTU_VM_IP>
```

Set `ENABLE_HADOOP_HIVE=true` in `.env` (or pass `--with-hadoop-hive` / `--without-hadoop-hive` to `src.load.run_pipeline`) when running with Hadoop/Hive.

## Documentation

- [System Maintenance Guide](docs/MAINTENANCE.md) — Git hygiene, RBAC, checklists, backups, troubleshooting
- [Performance & Reliability Guide](docs/PERFORMANCE_AND_RELIABILITY.md) — SLOs, efficiency, fault tolerance, scaling roadmap
- [User Request & Decision Log](docs/USER_REQUEST_LOG.md) — recorded project instructions and decisions
- [Data Engineering Plan](docs/Data_engineering_draft.md)
- [Data Visualization Plan](docs/Data_visualization.md)
- [Statistical Data Analysis Plan](docs/Statistical_data_analysis.md)
