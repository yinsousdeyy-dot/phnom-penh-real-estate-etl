# 5-Developer Docker Migration, Onboarding & Operations Guide

**Project:** Phnom Penh Rental Market Intelligence (CADT DS-G2 — Data Engineering, Data Visualization, Statistical Data Analysis)  
**Audience:** 5 developers onboarding onto the project and migrating their daily workflow to **Docker containers**  
**Tone:** Simple, plain English (B1–B2 friendly)  
**Last Updated:** 2026-12-17  

This guide helps a 5-developer team move onto **Docker** quickly, avoid *"it works on my laptop"* problems, stay **secure on campus or home Wi-Fi**, and match container usage to **each developer's actual hardware spec**.

It covers 5 core areas:
1. [Setup (Docker, Hardware Profiles & Security)](#1-setup-docker-hardware-profiles--security)
2. [Ubuntu Server Hosting Setup](#2-ubuntu-server-hosting-setup)
3. [Understanding Apache Hive](#3-understanding-apache-hive)
4. [ETL Workflow](#4-etl-workflow)
5. [Power BI (Connection, Model & Refresh)](#5-power-bi-connection-model--refresh)

---

## 0. The Big Strategy for 5 Developers

Do **not** force all 5 laptops to run Hadoop, YARN, Hive, Airflow, PostgreSQL, and Streamlit at the same time. That slows down 8–16 GB laptops and wastes setup hours.

Instead, use the **Hub-and-Spoke Docker Setup**:
- **1 strong host machine (32 GB RAM)** runs the shared **Ubuntu Server VM** (Docker PostgreSQL + Airflow + Hadoop HDFS/YARN + Apache Hive).
- **All 5 developers** run only the lightweight local profile they actually need on their own laptop (using Docker for PostgreSQL/Airflow when needed, or connecting directly to the shared Ubuntu Server).

### What Is Containerized Today (Important Check)

| Component | Runs in Docker Today? | Where It Lives |
| :--- | :---: | :--- |
| PostgreSQL 15 (`staging`, `dw`, `mart`) | **Yes** | `docker-compose.yml` (`postgres`) |
| Apache Airflow 2.9.3 (init, webserver, scheduler) | **Yes** | `docker-compose.yml` + `Dockerfile.airflow` |
| Streamlit Dashboard | Local Python *(optional Docker snippet below)* | `streamlit_app.py` / `dashboard/app.py` |
| Hadoop HDFS + YARN + Apache Hive | Native on Ubuntu Server VM *(best for stability & RAM)* | `scripts/setup_ubuntu_hadoop_hive.sh` |
| Power BI Desktop | Native Windows app *(cannot run in Linux Docker)* | Connects to `mart.*` or `data/powerbi/*.csv` |

---

## 1. Setup (Docker, Hardware Profiles & Security)

### 1.1 Choose Your Hardware Profile First

Pick the profile that fits **both** your laptop's RAM and your team role:

| Profile | Laptop RAM | What You Run Locally | Approx. RAM Used | Best For |
| :--- | :---: | :--- | :---: | :--- |
| **Light** | **8 GB** | Python `.venv` + `data/powerbi/*.csv` (`--skip-db`), **or** `postgres` container only | `~0.2–0.5 GB` | Scraper / Survey (Soeurn Tola), Transform / QA (Yin Sousdey), Power BI (Thy Sereythi), Hive developer working over SSH (Ann Pengny) |
| **Standard** | **16 GB** | Full local Docker stack: `postgres` + `airflow-webserver` + `airflow-scheduler` (`ENABLE_HADOOP_HIVE=false`) | `~3–4 GB` | Full ETL & Airflow testing, SQL/RBAC verification |
| **Host / Server** | **32 GB** | VirtualBox **Ubuntu Server VM (16 GB RAM, 4–6 vCPU)** running Docker + Hadoop + Hive | `16 GB` VM (`16 GB` left for Windows) | Central team host (Pa Borey) |

### 1.2 Prerequisites (Every Developer)

1. **Git** (`git --version`) — installed on Windows, macOS, or Linux.
2. **Python 3.11+** (`python --version`) — for local scripts, `pytest`, and Streamlit.
3. **Docker Desktop** (Windows/macOS) or **Docker Engine + Compose plugin** (Linux/Ubuntu) — required for **Standard** and **Host** profiles (and for **Light** if running local PostgreSQL).
   - *Windows Docker Desktop tip:* Enable **WSL 2** backend.
   - *Cap Docker memory on Windows* so Docker never freezes your laptop: create `C:\Users\<YourName>\.wslconfig`:
     ```ini
     [wsl2]
     memory=4GB      # Use 2GB on 8 GB laptops, 4GB-6GB on 16 GB laptops
     processors=2    # Use 2-4 based on your CPU
     swap=2GB
     ```
     Then restart Docker Desktop (or run `wsl --shutdown` in PowerShell and reopen Docker).

### 1.3 Step-by-Step 5-Minute Setup

```powershell
# 1. Clone the repository
git clone <YOUR_GITHUB_REPO_URL>
cd phnom-penh-real-estate-etl

# 2. Create a personal feature branch (never code directly on main)
git checkout -b feature/PPDE-XX-your-task

# 3. Create your own local .env with unique random passwords & Airflow keys
#    (Look at .env.example to see every setting explained.)
python scripts/setup_env.py

# 4. Create a Python virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # On Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# 5. Verify all unit tests pass (currently 69 tests)
python -m pytest -q
```

Now start containers based on your **hardware profile**:

- **Light (no Docker at all — 8 GB laptop):**
  ```powershell
  python -m src.load.run_pipeline --skip-db
  streamlit run dashboard/app.py
  ```
- **Light (PostgreSQL container only — ~200 MB RAM):**
  ```powershell
  docker compose up -d postgres
  python scripts/sync_pg_roles.py
  ```
- **Standard (full local PostgreSQL + Airflow stack — 16 GB laptop):**
  ```powershell
  docker compose up -d --build
  python scripts/sync_pg_roles.py
  docker compose ps   # Wait until postgres, webserver & scheduler show (healthy)
  ```
  Open Airflow UI at `http://localhost:8080` using `AIRFLOW_ADMIN_USER` and `AIRFLOW_ADMIN_PASSWORD` from your local `.env`.

- **When connecting to the shared Ubuntu Server instead of running local Docker:**
  Edit your local `.env` (never commit it!) and change `POSTGRES_HOST=localhost` (and Hadoop/Hive hosts if needed) to the Ubuntu VM IP (e.g., `192.168.1.50`), then verify:
  ```powershell
  python scripts/test_ubuntu_connections.py --host 192.168.1.50
  ```

### 1.4 Optional: Per-Laptop Memory Caps & Localhost-Only Ports (`docker-compose.override.yml`)

By default, `docker-compose.yml` binds ports `5432` and `8080` on all network interfaces (`0.0.0.0`) so teammates can reach the shared server. **On a personal laptop using campus or café Wi-Fi**, add a local, untracked `docker-compose.override.yml` to lock ports to `127.0.0.1` and cap container RAM:

```yaml
# Save locally on your laptop (do NOT commit into Git; add to .gitignore or .git/info/exclude)
services:
  postgres:
    ports: !override
      - "127.0.0.1:${POSTGRES_PORT:-5432}:5432"
    mem_limit: 512m
    cpus: 1.0

  airflow-webserver:
    ports: !override
      - "127.0.0.1:8080:8080"
    mem_limit: 1536m
    cpus: 1.0

  airflow-scheduler:
    mem_limit: 1536m
    cpus: 1.0
```

> **Tip (optional):** If the team wants to containerize Streamlit too later, you can add a small `streamlit` service in `docker-compose.yml` running `streamlit run dashboard/app.py --server.port 8501 --server.address 0.0.0.0` behind `127.0.0.1:8501:8501` (or with Docker Compose `profiles`).

### 1.5 Security Rules for All 5 Developers

| Rule | What to Do | Why It Matters |
| :--- | :--- | :--- |
| **1. Unique `.env` per laptop** | Every developer runs `python scripts/setup_env.py` locally. **Never** commit `.env` or `.streamlit/secrets.toml`, and **never** paste passwords in group chat. | One leaked laptop never exposes another developer's or the server's database. |
| **2. Rotate keys when needed** | Run `python scripts/setup_env.py --regenerate` then `python scripts/sync_pg_roles.py`. | Clean password rotation whenever a teammate leaves or a key is exposed. |
| **3. Least-privilege RBAC** | Use `etl_writer` for ETL writes, `viz_reader` for Power BI / Streamlit / SDA reads (`mart.*` only). Keep `etl_admin` only for schema setup, backups, and `sync_pg_roles.py`. | A dashboard user cannot read raw `staging.*` or modify `dw.*` tables. |
| **4. Lock laptop ports on public Wi-Fi** | Use the `127.0.0.1:...` override above when working at cafés or on shared campus Wi-Fi. | Stops strangers on the same Wi-Fi from scanning your Postgres/Airflow ports. |
| **5. Zero PII & zero fake data** | Never upload raw Google Form exports with names/phones/emails. Keep `generate_sample_data.py` inside `tests/` only. | Protects student privacy and keeps analytics honest. |
| **6. Keep images & configs tight** | Keep `AIRFLOW__WEBSERVER__EXPOSE_CONFIG: "false"`, keep Docker log rotation (`10m × 3`, already in `docker-compose.yml`), and never run unknown commands as `root`. | Prevents leaking secrets in the UI and stops logs from filling your disk. |
| **7. Clean Git habits** | Run `git status` and `python -m pytest -q` before every push. Let GitHub Actions CI pass before merging a PR into `main`. | Catches accidental `.env` files, CRLF errors, and broken tests automatically. |

### 1.6 Useful Daily Docker Commands

```powershell
docker compose ps                     # Check container status & health
docker compose logs -f airflow-scheduler   # Watch live scheduler logs
docker compose stop                   # Pause containers (keeps all DB data)
docker compose up -d                  # Resume paused containers
docker compose down                   # Stop & remove containers (keeps DB volume)
docker compose down -v                # DANGER: deletes PostgreSQL data volume!
```

---

## 2. Ubuntu Server Hosting Setup

One team member with a strong machine (**32 GB RAM**, e.g., Pa Borey) hosts the shared **Ubuntu Server VM**.

### 2.1 VirtualBox VM Settings

| Setting | Recommended Value | Why |
| :--- | :--- | :--- |
| OS | Ubuntu Server **22.04 LTS** or **24.04 LTS** | Long-term support, no GUI overhead. |
| RAM | **16 GB** (`16384 MB`) | Fits Docker Postgres + Airflow + Hadoop + Hive while leaving 16 GB for Windows. |
| CPU | **4–6 vCPUs** | Keeps Airflow, YARN, and HiveServer2 responsive. |
| Disk | **60–80 GB** (VDI, dynamically allocated) | Enough for Docker images, HDFS Bronze history, logs, and `pg_dump` backups. |
| Network | **Bridged Adapter** *(same room/LAN)* **or** **NAT + Port Forwarding** *(laptop only)* | Bridged gives the VM its own LAN IP (e.g., `192.168.1.50`). |

> **Working remotely from home?** Instead of opening ports on your home router, install a free private mesh VPN like **Tailscale** or **ZeroTier** on the Ubuntu VM and the 5 developers' laptops. Every teammate gets a private, encrypted IP.

### 2.2 Install Docker & Harden Ubuntu Server

SSH into the fresh Ubuntu VM and run:

```bash
# 1. Update OS and install Docker Engine + Compose plugin
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl gnupg git python3-pip python3-venv ufw
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
# Log out and back in so the docker group takes effect!
```

```bash
# 2. Configure UFW firewall — restrict to your private team LAN subnet when possible
#    Example LAN subnet: 192.168.1.0/24 (change to match your router or Tailscale 100.64.0.0/10)
LAN="192.168.1.0/24"
sudo ufw default deny incoming
sudo ufw default allow outgoing
for port in 22 5432 8080 8088 9000 9864 9870 10000 8501; do
    sudo ufw allow from "${LAN}" to any port "${port}" proto tcp
done
sudo ufw enable
sudo ufw status verbose
```

```bash
# 3. Recommended SSH hardening (after copying your teammates' public SSH keys to ~/.ssh/authorized_keys)
sudo sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
sudo sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl reload ssh
```

### 2.3 Deploy the Project Stack on Ubuntu Server

```bash
# 1. Clone repo & set up Python environment
git clone <YOUR_GITHUB_REPO_URL>
cd phnom-penh-real-estate-etl
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Generate strong .env credentials
python scripts/setup_env.py

# 3. Start PostgreSQL + Apache Airflow in Docker
docker compose up -d --build
docker compose ps   # Confirm all 3 running containers report (healthy)

# 4. Sync RBAC passwords & grants (also runs automatically on fresh DB init)
python scripts/sync_pg_roles.py

# 5. Install & start Hadoop HDFS, YARN & Apache Hive 3.1.3 (uses Java 8 for Hive automatically)
chmod +x scripts/setup_ubuntu_hadoop_hive.sh scripts/manage_ubuntu_services.sh
./scripts/setup_ubuntu_hadoop_hive.sh

# 6. Enable Hadoop/Hive in .env (use the VM IP or host.docker.internal inside Docker Airflow)
#    Set ENABLE_HADOOP_HIVE=true, HDFS_NAMENODE_HOST, YARN_RM_HOST, HIVE_HOST, HDFS_USER, HIVE_USER
nano .env

# 7. Restart Airflow containers so they pick up the updated .env
docker compose up -d airflow-webserver airflow-scheduler

# 8. Verify every single service responds
python scripts/test_ubuntu_connections.py --host "$(hostname -I | awk '{print $1}')"
```

### 2.4 Milestone Snapshots, Reboots & Backups

1. **Take 3 VirtualBox Snapshots** (for 30-second recovery before a demo):
   - `01-ubuntu-base` — right after OS + SSH + Docker + UFW.
   - `02-docker-hadoop-ok` — right after `test_ubuntu_connections.py` passes `6/6`.
   - `03-demo-ready` — right before class presentation with fresh data loaded.
2. **After every VM reboot:** Docker containers restart automatically (`restart: unless-stopped`). Restart Hadoop & Hive with:
   ```bash
   ./scripts/manage_ubuntu_services.sh start
   ./scripts/manage_ubuntu_services.sh status
   ```
   *(To make Hadoop & Hive start automatically on boot, see the `systemd` snippet in [PERFORMANCE_AND_RELIABILITY.md](./PERFORMANCE_AND_RELIABILITY.md#4-auto-start-on-ubuntu-vm-reboot).)*
3. **Daily / pre-demo PostgreSQL backup** (saves compressed `.sql.gz` into `data/backups/`, keeps newest 7):
   ```bash
   python scripts/backup_warehouse.py
   ```
4. **Private lab warning:** Never expose Hadoop (`9000`, `9864`, `9870`), YARN (`8088`), or Hive (`10000`) to the public internet because they use `dfs.permissions.enabled=false` and `hive.server2.authentication=NONE` for classroom simplicity.

---

## 3. Understanding Apache Hive

### 3.1 What Is Hive in One Sentence?

**Apache Hive is an SQL layer on top of Hadoop HDFS files.** It lets you write familiar SQL (`SELECT`, `GROUP BY`, `AVG`) to query plain CSV files stored inside HDFS, without writing Java code.

### 3.2 Hive vs. PostgreSQL in Our Project

| Question | Apache Hive (`phnom_penh_lake`) | PostgreSQL (`dw.*` / `mart.*`) |
| :--- | :--- | :--- |
| **Role** | **Data Lake** (archive, raw replay, big-file history) | **Data Warehouse** (fast Star Schema serving) |
| **Where data lives** | CSV files inside Hadoop HDFS (`/phnom_penh/...`) | Relational tables & indexes in Docker volume |
| **Speed** | Slower startup (batch analytics) | Very fast (milliseconds, indexed) |
| **Who reads it** | Data Engineers & HiveQL/SDA checks | Power BI, Streamlit, SDA runner (via `viz_reader`) |
| **If `dw` is wiped** | Keeps every raw daily file in Bronze for replay | Rebuilt from HDFS Bronze or `pg_dump` backup |

### 3.3 Our 3 Medallion Layers in Hive (`sql/05_hive_datalake.hql`)

All tables live inside Hive database **`phnom_penh_lake`** (configurable via `HIVE_DATABASE` and `HDFS_BASE_DIR` in `.env` — `src/load/load_hive.py` substitutes them automatically):

| Layer | Hive Object | HDFS Path | What It Contains |
| :--- | :--- | :--- | :--- |
| **Bronze** | `bronze_web_listings` | `/phnom_penh/bronze/web/dt=YYYY-MM-DD/` | Untouched raw scraped CSVs (parsed with `OpenCSVSerde`, skips header line). |
| **Silver** | `silver_rental_listings` | `/phnom_penh/silver/dt=YYYY-MM-DD/` | Cleaned, standardized CSVs (30 `STRING` columns so `OpenCSVSerde` never crashes on messy text). |
| **Gold** | `gold_yarn_district_summary` | `/phnom_penh/gold/yarn_district_summary/dt=YYYY-MM-DD/` | Aggregated rent & listing counts per Khan computed by YARN MapReduce (`yarn_district_summary.py`). |
| **View** | `vw_hive_district_rent_summary` | *(logical view over Silver)* | Safely casts Silver text columns to `DOUBLE` and calculates `AVG`, `PERCENTILE_APPROX`, and outlier counts. |

### 3.4 Four Things Every Developer Should Know About Hive Here

1. **External Tables (`CREATE EXTERNAL TABLE`):** Hive only points to the HDFS folder. If you run `DROP TABLE`, **your CSV files in HDFS stay completely safe**.
2. **Partitions (`PARTITIONED BY (dt STRING)`):** Each day's data is stored in its own folder (`dt=2026-12-17`). When you query `WHERE dt = '2026-12-17'`, Hive reads only that one folder. After uploading a file to HDFS, `src/load/load_hive.py` runs `ALTER TABLE ... ADD IF NOT EXISTS PARTITION (...)` so Hive discovers it.
3. **Java 8 vs. Java 11:** Hadoop 3.3.6 runs on **OpenJDK 11**, while Hive 3.1.3 requires **OpenJDK 8** (otherwise Hive throws a `URLClassLoader` error). Our bootstrap script `scripts/setup_ubuntu_hadoop_hive.sh` installs both and pins Java 8 inside `/opt/hive/conf/hive-env.sh`.
4. **Embedded Derby Metastore:** For simplicity, Hive stores table metadata in a local Derby folder (`~/hive_metastore_db`). Keep `HiveServer2` running as the single gateway (port `10000`) and connect with `beeline` or Python `impyla` instead of launching two local Hive CLIs at once.

### 3.5 Quick HiveQL Commands (On Ubuntu Server)

```bash
# Connect to HiveServer2 via Beeline
beeline -u "jdbc:hive2://localhost:10000/phnom_penh_lake" -n "$USER"
```

```sql
-- 1. List tables and views
SHOW TABLES;

-- 2. Confirm today's date partition is registered
SHOW PARTITIONS bronze_web_listings;
SHOW PARTITIONS silver_rental_listings;

-- 3. Check district rent summary
SELECT district_khan, total_listings, avg_monthly_rent_usd, approx_median_rent_usd
FROM vw_hive_district_rent_summary
ORDER BY total_listings DESC
LIMIT 10;
```

---

## 4. ETL Workflow

The ETL pipeline (`dags/phnom_penh_etl_dag.py`) runs **automatically every day at `02:00`** (with `max_active_runs=1`, `dagrun_timeout=2h`, `retries=2` with exponential backoff, and an optional webhook failure alert via `ALERT_WEBHOOK_URL`).

```mermaid
flowchart LR
    subgraph G1["1. ingestion_layer"]
        T1["extract_live_web_listings\n(30m timeout)"]
        T2["validate_raw_extract"]
        T3["upload_raw_to_hdfs_bronze*"]
        T1 --> T2 --> T3
    end

    subgraph G2["2. staging_and_transformation_layer"]
        T4["load_to_staging\n(atomic + batch 500)"]
        T5["transform_and_clean\n(7 quality steps)"]
        T6["upload_clean_to_hdfs_silver*"]
        T7["run_yarn_summary_job*\n(30m timeout)"]
        T8["register_hive_datalake*"]
        T4 --> T5 --> T6 --> T7 --> T8
    end

    subgraph G3["3. warehouse_quality_and_serving_layer"]
        T9["load_star_schema\n(idempotent upsert)"]
        T10["run_data_quality_checks\n(6 rules + audit log)"]
        T11["refresh_reporting_views\n(CONCURRENTLY)"]
        T12["export_bi_star_schema\n(atomic CSVs)"]
        T9 --> T10 --> T11 --> T12
    end

    G1 --> G2 --> G3
```
*\*Tasks marked with `*` are cleanly skipped when `ENABLE_HADOOP_HIVE=false`.*

### 4.1 Task-by-Task Reference

| # | Airflow Task ID | Code / SQL File | What It Does | Built-In Safety / Speed |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `extract_live_web_listings` | `src/extract/scrape_portals.py` | Scrapes Khmer24, Realestate.com.kh, IPS Cambodia into `data/raw/YYYY-MM-DD/web_listings.csv`. | `robots.txt` domain cache, `2s` delay, `requests.Session` + retries, strips phone/email PII, drops `"For Sale"` / `"លក់"` posts. |
| 2 | `validate_raw_extract` | `src/extract/scrape_portals.py` | Checks file exists, is non-empty, and has all 6 required raw columns. | Stops early before touching the database. |
| 3 | `upload_raw_to_hdfs_bronze` | `src/load/hdfs_client.py` | Uploads raw CSV to `/phnom_penh/bronze/web/dt=...`. | WebHDFS retry (3×) with file re-open on 307 redirect. |
| 4 | `load_to_staging` | `src/load/load_staging.py` | Reloads `staging.stg_web_listings` as `etl_writer`. | `TRUNCATE` + batched `INSERT` (`chunksize=500`) inside **one transaction**. |
| 5 | `transform_and_clean` | `src/transform/clean_merge.py` & `quality_rules.py` | Aligns schema, KHR→USD (`4,050`), 14 Khans, `Shophouse` fix, Khmer amenities, median/mode imputation, bounds (`$30–$10k`, `10–1,500 sqm`), dedup, IQR/Z-score outlier tagging, SHA-256 `listing_hash`. | Explicit `$`/`USD` prices are never divided as KHR; writes `clean_rental_listings.csv` atomically. |
| 6 | `upload_clean_to_hdfs_silver` | `src/load/hdfs_client.py` | Uploads cleaned CSV to `/phnom_penh/silver/dt=...`. | Preserves cleaned snapshot per date. |
| 7 | `run_yarn_summary_job` | `src/transform/yarn_district_summary.py` | Runs Python Hadoop Streaming MapReduce on YARN → HDFS Gold. | Standard-library Python only. *(Skips with `SKIPPED_NO_LOCAL_HADOOP_CLI` when run inside Docker Airflow without `hadoop` CLI.)* |
| 8 | `register_hive_datalake` | `src/load/load_hive.py` + `sql/05_hive_datalake.hql` | Creates Hive tables if missing and registers `dt=YYYY-MM-DD` partitions. | Substitutes custom `HIVE_DATABASE`/`HDFS_BASE_DIR`; uses `impyla` (Docker) or `beeline` (Ubuntu). |
| 9 | `load_star_schema` | `src/load/load_warehouse.py` | Upserts 4 `dw.dim_*` tables and `dw.fact_rental_listings` via `ON CONFLICT (listing_hash)`. | Batch dimension upserts, `itertuples()`, checks `information_schema` before `ALTER TABLE`, fully idempotent. |
| 10 | `run_data_quality_checks` | `sql/03_data_quality.sql` | Checks Completeness (`<1%`), Uniqueness, Validity, Consistency (14 Khans), zero sample markers, zero PII. | Halts DAG on failure; logs every `PASSED` and `FAILED` run to `dw.dq_audit_log`. |
| 11 | `refresh_reporting_views` | `src/load/load_warehouse.py` + `sql/04_reporting_views.sql` | Refreshes 3 `mart.*` materialized views. | Tries `CONCURRENTLY` first (no reader downtime), falls back cleanly in separate transactions (never aborted-tx crashes). |
| 12 | `export_bi_star_schema` | `src/load/export_powerbi.py` | Writes 7 Star Schema CSVs into `data/powerbi/`. | Atomic `os.replace` writes; reads requested `batch_date` CSV first. |

### 4.2 Running ETL from the Command Line

```powershell
# Offline test / quick snapshot refresh (no PostgreSQL, no Hadoop)
python -m src.load.run_pipeline --skip-db

# Full DB run using an existing raw file (fast debugging, no internet scrape)
python -m src.load.run_pipeline --batch-date 2026-12-17 --skip-scrape

# Force Hadoop/Hive ON or OFF regardless of .env
python -m src.load.run_pipeline --with-hadoop-hive
python -m src.load.run_pipeline --without-hadoop-hive
```

*Phase-2 student survey note:* `src/extract/load_survey.py` strips PII columns (names, student IDs, emails, phones, Telegram) and maps Google Form headers. `generate_if_missing` defaults to **`False`** so missing survey files raise a clear error instead of generating fake data.

### 4.3 Debugging a Failed ETL Run

1. Open the failed (red) task in **Airflow UI (`:8080`)** → click **Log**.
2. If `run_data_quality_checks` failed, inspect the audit table:
   ```sql
   SELECT checked_at, status, total_rows, outlier_rows, message
   FROM dw.dq_audit_log
   ORDER BY checked_at DESC
   LIMIT 5;
   ```
3. Reproduce locally without re-scraping the websites:
   ```powershell
   python -m src.load.run_pipeline --batch-date YYYY-MM-DD --skip-scrape --without-hadoop-hive
   ```

---

## 5. Power BI (Connection, Model & Refresh)

### 5.1 Two Ways to Connect

| Option | When to Use | How to Connect |
| :--- | :--- | :--- |
| **Option A: CSV Snapshot** *(Recommended for 8 GB laptops & safe demo)* | Works offline, syncs via Git (`data/powerbi/`), matches Streamlit Cloud. | **Home → Get Data → Text/CSV** → import the 5 Star Schema CSVs (plus 2 optional `vw_*` CSVs) from `data/powerbi/`. **Set File Origin = `65001: Unicode (UTF-8)`** so Khmer listing titles display cleanly! |
| **Option B: Live PostgreSQL** *(Recommended for live server demo)* | Reads fresh daily data directly from the Ubuntu Server or local Docker Postgres. | **Home → Get Data → PostgreSQL database** → Server: `<VM_IP>:5432` (or `localhost:5432`), Database: `phnom_penh_realestate`, Auth: **Database** using **`viz_reader`** (never `etl_admin`!). Select only **`mart.*`** views (`mart.vw_rental_listings`, `mart.vw_dim_*`, or `mart.vw_district_rent_summary`). |

### 5.2 Star Schema Model Relationships

```mermaid
erDiagram
    dim_location ||--o{ fact_rental_listings : "location_key (1:*)"
    dim_property_type ||--o{ fact_rental_listings : "property_type_key (1:*)"
    dim_date ||--o{ fact_rental_listings : "date_key (1:*)"
    dim_source ||--o{ fact_rental_listings : "source_key (1:*)"
```

- Connect all 4 `dim_*` tables to `fact_rental_listings` as **One-to-Many (`1:*`), Single cross-filter direction**.
- Keep `vw_district_rent_summary.csv` and `vw_property_type_summary.csv` **disconnected** (standalone) if you import them — linking them causes double-counting and ambiguous paths.

### 5.3 Essential Import Settings

| Setting | Apply To | Value |
| :--- | :--- | :--- |
| **File Origin** | All CSVs (especially `fact_rental_listings.csv`) | `65001: Unicode (UTF-8)` |
| **Data Category** | `dim_location[latitude]` / `[longitude]` | `Latitude` / `Longitude` |
| **Data Category** | `fact_rental_listings[image_url]` | `Image URL` |
| **Summarization** | All `*_key`, `latitude`, `longitude`, `distance_to_cadt_km`, `bedrooms` | `Don't summarize` |
| **Hide in Report View** | Foreign keys + `listing_hash` in `fact_rental_listings` | Hidden |

### 5.4 Starter DAX Measures

```dax
Total Listings       = COUNTROWS(fact_rental_listings)
Median Monthly Rent  = MEDIAN(fact_rental_listings[monthly_rent_usd])
Average Monthly Rent = AVERAGE(fact_rental_listings[monthly_rent_usd])
Avg Price per Sqm    = AVERAGE(fact_rental_listings[price_per_sqm])
Outlier Listings     = CALCULATE(COUNTROWS(fact_rental_listings), fact_rental_listings[is_outlier] = TRUE())
Budget Share (<$300) = DIVIDE(
                           CALCULATE(COUNTROWS(fact_rental_listings), fact_rental_listings[monthly_rent_usd] < 300),
                           [Total Listings],
                           0
                       )
```

### 5.5 Consistent Color Palette (Matches Streamlit `dashboard/theme.py`)

| Property Type | Hex Code | Meaning / Other Tokens | Hex Code |
| :--- | :---: | :--- | :---: |
| Condominium | `#1D4ED8` | Focal / Prime Hub | `#1D4ED8` |
| Borey/House | `#0F766E` | Other District (Muted) | `#64748B` |
| Studio/Apartment | `#D97706` | Above City Median (`▲`) | `#DC2626` |
| Student Room | `#16A34A` | Below City Median (`▼`) | `#0D9488` |
| Shophouse | `#7C3AED` | — | — |

### 5.6 Team Refresh & Version Control Tips

- **Refreshing CSV data:** Run `git pull` (or `python -m src.load.run_pipeline --skip-db`), open Power BI Desktop, click **Home → Refresh**.
- **Avoiding `.pbix` merge conflicts:** `.pbix` is a binary file — Git cannot merge two people's `.pbix` edits. Assign **1 Power BI owner** (e.g., Thy Sereythi) to edit the master `.pbix` at a time, and export a PDF/screenshot for PR review.
- **Full chart-by-chart playbook:** See `powerbi.md` (and `PowerBI_Guide_Pa_Borey.docx`) in the repository for detailed study cases and visual field mappings.

---

## 6. Quick Troubleshooting

| Problem | Fix |
| :--- | :--- |
| Docker freezes an 8 GB Windows laptop | Add `.wslconfig` (`memory=2GB`), run `wsl --shutdown`, and use the **Light** profile (`docker compose up -d postgres` or `--skip-db`). |
| `docker compose up` complains `.env` is missing | Run `python scripts/setup_env.py`. |
| `password authentication failed` for `etl_writer` / `viz_reader` | Run `python scripts/sync_pg_roles.py`. |
| Power BI `viz_reader` says `permission denied` | Make sure you selected a **`mart.*`** view (not `dw.*` or `staging.*`). On an older DB, run `python scripts/sync_pg_roles.py --apply-views`. |
| Hive / Hadoop unreachable after VM reboot | SSH into Ubuntu and run `./scripts/manage_ubuntu_services.sh start`. |
| `bad interpreter: bash\r` on Ubuntu | Run `sed -i 's/\r$//' scripts/*.sh sql/*.sh` and check `.gitattributes`. |
