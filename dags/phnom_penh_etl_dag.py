"""Apache Airflow DAG for the Phnom Penh Real Estate & Rental Market ETL Pipeline.

Organized into 3 clean Airflow TaskGroups (strictly Secondary Live Web Scraping):
  1. ingestion_layer
       - extract_live_web_listings : Polite robots.txt-verified live scraping
       - validate_raw_extract      : Verifies non-empty CSV & required schema columns
  2. staging_and_transformation_layer
       - load_to_staging           : Truncates & bulk-loads untouched raw CSV into staging
       - transform_and_clean       : Schema align, KHR->USD, 14 Khans, dedup, median/mode, IQR/Z-score
  3. warehouse_quality_and_serving_layer
       - load_star_schema          : Idempotent upserts into dw.dim_* and dw.fact_rental_listings
       - run_data_quality_checks   : 4-pillar SQL assertion gates (completeness, uniqueness, validity, consistency)
       - refresh_reporting_views   : Refreshes PostgreSQL mart materialized views for viz_reader
       - export_bi_star_schema     : Writes normalized Star Schema CSVs into data/powerbi/ for Power BI & Streamlit
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.utils.task_group import TaskGroup

from src.extract.scrape_portals import extract_web_listings, validate_raw_extract
from src.load.export_powerbi import export_star_schema_files
from src.load.load_staging import load_raw_files_to_staging
from src.load.load_warehouse import (
    load_star_schema,
    refresh_reporting_views,
    run_data_quality_checks,
)
from src.transform.quality_rules import run_transform_pipeline


def _task_extract_live_web_listings(batch_date: str) -> str:
    return str(extract_web_listings(batch_date=batch_date, mode="live"))


def _task_validate_raw_extract(ti) -> dict:
    csv_path = ti.xcom_pull(task_ids="ingestion_layer.extract_live_web_listings")
    return validate_raw_extract(csv_path)


def _task_load_to_staging(batch_date: str) -> dict:
    return load_raw_files_to_staging(batch_date=batch_date)


def _task_transform_and_clean(batch_date: str) -> dict:
    df_clean, out_path = run_transform_pipeline(batch_date=batch_date, use_db=True)
    return {"clean_rows": int(len(df_clean)), "output_csv": str(out_path)}


def _task_load_star_schema(batch_date: str) -> dict:
    upserted = load_star_schema(batch_date=batch_date)
    return {"upserted_fact_rows": int(upserted)}


def _task_run_data_quality_checks() -> str:
    run_data_quality_checks()
    return "DQ_PASSED"


def _task_refresh_reporting_views() -> str:
    refresh_reporting_views()
    return "MART_VIEWS_REFRESHED"


def _task_export_bi_star_schema(batch_date: str) -> dict:
    paths = export_star_schema_files(batch_date=batch_date)
    return {name: str(path) for name, path in paths.items()}


default_args = {
    "owner": "cadt-ds-g2",
    "depends_on_past": False,
    "email": [os.getenv("AIRFLOW_ADMIN_EMAIL", "admin@cadt.edu.kh")],
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="phnom_penh_real_estate_etl_dag",
    description="Automated Secondary-Source Live Web Scraping ETL & Star Schema Warehouse (Phnom Penh Real Estate)",
    default_args=default_args,
    start_date=datetime(2026, 11, 1),
    schedule="0 2 * * *",
    catchup=False,
    max_active_runs=1,
    tags=["cadt", "data-engineering", "etl", "live-scrape", "phnom-penh"],
) as dag:
    with TaskGroup(group_id="ingestion_layer", tooltip="Live portal scraping & raw schema validation") as tg_ingest:
        t_extract_web = PythonOperator(
            task_id="extract_live_web_listings",
            python_callable=_task_extract_live_web_listings,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_validate_raw = PythonOperator(
            task_id="validate_raw_extract",
            python_callable=_task_validate_raw_extract,
        )

        t_extract_web >> t_validate_raw

    with TaskGroup(group_id="staging_and_transformation_layer", tooltip="Raw staging load & 7-step Pandas cleaning") as tg_transform:
        t_load_staging = PythonOperator(
            task_id="load_to_staging",
            python_callable=_task_load_to_staging,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_transform_clean = PythonOperator(
            task_id="transform_and_clean",
            python_callable=_task_transform_and_clean,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_load_staging >> t_transform_clean

    with TaskGroup(group_id="warehouse_quality_and_serving_layer", tooltip="Star Schema load, SQL DQ gates, Mart views & Power BI export") as tg_serve:
        t_load_star_schema = PythonOperator(
            task_id="load_star_schema",
            python_callable=_task_load_star_schema,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_data_quality = PythonOperator(
            task_id="run_data_quality_checks",
            python_callable=_task_run_data_quality_checks,
        )

        t_refresh_views = PythonOperator(
            task_id="refresh_reporting_views",
            python_callable=_task_refresh_reporting_views,
        )

        t_export_bi = PythonOperator(
            task_id="export_bi_star_schema",
            python_callable=_task_export_bi_star_schema,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_load_star_schema >> t_data_quality >> t_refresh_views >> t_export_bi

    tg_ingest >> tg_transform >> tg_serve
