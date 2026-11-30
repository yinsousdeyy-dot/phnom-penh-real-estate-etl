# Phnom Penh Rental Market Intelligence

Automated data pipeline, Star Schema data warehouse, and executive Streamlit BI dashboard tracking residential rental pricing and supply across all 14 districts (Khans) of Phnom Penh.

## Architecture
1. **Live Collection (`src/extract/scrape_portals.py`):** Polite, scheduled extraction from Khmer24, Realestate.com.kh, and IPS Cambodia (`robots.txt` respected, 2s rate limit, PII stripped).
2. **Standardization & Quality (`src/transform/`):** Unified USD pricing (`4,050 KHR = $1`), 14-district normalization, deduplication, median/mode imputation, and non-destructive IQR outlier tagging.
3. **Data Warehouse & BI Layer (`sql/`, `src/load/`, `dags/`):** PostgreSQL Star Schema (`dw.*`), read-only reporting views (`mart.*`), Power BI CSV exports (`data/powerbi/`), and daily Apache Airflow orchestration.
4. **Executive Dashboard (`dashboard/app.py`):** Clean 5-tab Streamlit BI dashboard (`Overview`, `Districts`, `Pricing & Size`, `Map & Listings`, `Data & Export`).

## Quick Start

```powershell
# 1. Generate local .env credentials & Airflow keys
python scripts/setup_env.py

# 2. Install dependencies & run tests
pip install -r requirements.txt
python -m pytest -q

# 3. Run live ETL & export BI tables
python -m src.load.run_pipeline --skip-db

# 4. Launch dashboard
streamlit run dashboard/app.py
```

### Full Stack (PostgreSQL + Apache Airflow)
```powershell
docker compose up -d --build
```
Connect Power BI Desktop either directly to PostgreSQL (`viz_reader` → `mart.*`) or to the relational CSV files in `data/powerbi/`.
