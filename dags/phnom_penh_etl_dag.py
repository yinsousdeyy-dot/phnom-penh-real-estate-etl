"""Apache Airflow DAG for the Phnom Penh Real Estate & Rental Market ETL Pipeline.

Organized into 3 clean Airflow TaskGroups (strictly Secondary Live Web Scraping):
  1. ingestion_layer
       - extract_live_web_listings : Polite robots.txt-verified live scraping
       - validate_raw_extract      : Verifies non-empty CSV & required schema columns
       - upload_raw_to_hdfs_bronze : Archives untouched raw CSV into Hadoop HDFS Bronze
  2. staging_and_transformation_layer
       - load_to_staging           : Truncates & bulk-loads untouched raw CSV into staging
       - transform_and_clean       : Schema align, KHR->USD, 14 Khans, dedup, median/mode, IQR/Z-score
       - upload_clean_to_hdfs_silver : Archives cleaned CSV into Hadoop HDFS Silver
       - run_yarn_summary_job      : Runs Hadoop Streaming MapReduce summary on YARN
       - register_hive_datalake    : Registers Bronze/Silver/Gold partitions in Apache Hive
  3. warehouse_quality_and_serving_layer
       - load_star_schema          : Idempotent upserts into dw.dim_* and dw.fact_rental_listings
       - run_data_quality_checks   : 4-pillar SQL assertion gates (completeness, uniqueness, validity, consistency)
       - refresh_reporting_views   : Refreshes PostgreSQL mart materialized views for viz_reader
       - export_bi_star_schema     : Writes normalized Star Schema CSVs into data/powerbi/ for Power BI & Streamlit
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

import requests
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.utils.task_group import TaskGroup

from src.extract.scrape_portals import extract_web_listings, validate_raw_extract
from src.load.export_powerbi import export_star_schema_files
from src.load.hdfs_client import (
    run_yarn_district_summary_job,
    upload_clean_to_hdfs,
    upload_raw_web_to_hdfs,
)
from src.load.load_hive import register_hive_datalake
from src.load.load_staging import load_raw_files_to_staging
from src.load.load_warehouse import (
    load_star_schema,
    refresh_reporting_views,
    run_data_quality_checks,
)
from src.transform.quality_rules import run_transform_pipeline


logger = logging.getLogger(__name__)


def _env_flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _hadoop_hive_enabled() -> bool:
    return _env_flag("ENABLE_HADOOP_HIVE", "false")


def _notify_task_failure(context: dict) -> None:
    """Log structured failure details and optionally post to ALERT_WEBHOOK_URL."""
    ti = context.get("task_instance")
    dag_id = getattr(ti, "dag_id", "unknown_dag")
    task_id = getattr(ti, "task_id", "unknown_task")
    run_id = context.get("run_id", "unknown_run")
    exc = context.get("exception", "Unknown error")
    msg = f"[Airflow ALERT] DAG `{dag_id}` task `{task_id}` failed (run={run_id}): {exc}"
    logger.error(msg)

    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if webhook_url:
        try:
            requests.post(webhook_url, json={"text": msg, "content": msg}, timeout=(3, 5))
        except Exception as hook_exc:
            logger.warning("Failed to send failure alert to webhook: %s", hook_exc)


def _task_extract_live_web_listings(batch_date: str) -> str:
    return str(extract_web_listings(batch_date=batch_date, mode="live"))


def _task_validate_raw_extract(ti) -> dict:
    csv_path = ti.xcom_pull(task_ids="ingestion_layer.extract_live_web_listings")
    return validate_raw_extract(csv_path)


def _task_upload_raw_to_hdfs_bronze(batch_date: str) -> dict:
    if not _hadoop_hive_enabled():
        return {"status": "SKIPPED_HADOOP_HIVE_DISABLED", "batch_date": batch_date}
    return upload_raw_web_to_hdfs(batch_date=batch_date)


def _task_load_to_staging(batch_date: str) -> dict:
    return load_raw_files_to_staging(batch_date=batch_date)


def _task_transform_and_clean(batch_date: str) -> dict:
    df_clean, out_path = run_transform_pipeline(batch_date=batch_date, use_db=True)
    return {"clean_rows": int(len(df_clean)), "output_csv": str(out_path)}


def _task_upload_clean_to_hdfs_silver(batch_date: str) -> dict:
    if not _hadoop_hive_enabled():
        return {"status": "SKIPPED_HADOOP_HIVE_DISABLED", "batch_date": batch_date}
    return upload_clean_to_hdfs(batch_date=batch_date)


def _task_run_yarn_summary_job(batch_date: str) -> dict:
    if not _hadoop_hive_enabled():
        return {"status": "SKIPPED_HADOOP_HIVE_DISABLED", "batch_date": batch_date}
    return run_yarn_district_summary_job(batch_date=batch_date)


def _task_register_hive_datalake(batch_date: str, ti) -> dict:
    if not _hadoop_hive_enabled():
        return {"status": "SKIPPED_HADOOP_HIVE_DISABLED", "batch_date": batch_date}
    yarn_res = ti.xcom_pull(task_ids="staging_and_transformation_layer.run_yarn_summary_job") or {}
    include_gold = yarn_res.get("status") == "SUCCEEDED"
    return register_hive_datalake(batch_date=batch_date, include_gold=include_gold)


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
    "email_on_failure": _env_flag("AIRFLOW_EMAIL_ON_FAILURE", "false"),
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=30),
    "execution_timeout": timedelta(minutes=15),
    "on_failure_callback": _notify_task_failure,
}

with DAG(
    dag_id="phnom_penh_real_estate_etl_dag",
    description="Automated Live Web Scraping, Hadoop HDFS/YARN, Apache Hive & PostgreSQL Star Schema ETL",
    default_args=default_args,
    start_date=datetime(2026, 11, 1),
    schedule="0 2 * * *",
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=2),
    tags=["cadt", "data-engineering", "etl", "hadoop", "hive", "live-scrape", "phnom-penh"],
) as dag:
    with TaskGroup(group_id="ingestion_layer", tooltip="Live portal scraping, schema validation & HDFS Bronze archive") as tg_ingest:
        t_extract_web = PythonOperator(
            task_id="extract_live_web_listings",
            python_callable=_task_extract_live_web_listings,
            op_kwargs={"batch_date": "{{ ds }}"},
            execution_timeout=timedelta(minutes=30),
        )

        t_validate_raw = PythonOperator(
            task_id="validate_raw_extract",
            python_callable=_task_validate_raw_extract,
        )

        t_upload_hdfs_bronze = PythonOperator(
            task_id="upload_raw_to_hdfs_bronze",
            python_callable=_task_upload_raw_to_hdfs_bronze,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_extract_web >> t_validate_raw >> t_upload_hdfs_bronze

    with TaskGroup(
        group_id="staging_and_transformation_layer",
        tooltip="Raw staging load, 7-step cleaning, HDFS Silver, YARN MapReduce & Apache Hive registration",
    ) as tg_transform:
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

        t_upload_hdfs_silver = PythonOperator(
            task_id="upload_clean_to_hdfs_silver",
            python_callable=_task_upload_clean_to_hdfs_silver,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_yarn_summary = PythonOperator(
            task_id="run_yarn_summary_job",
            python_callable=_task_run_yarn_summary_job,
            op_kwargs={"batch_date": "{{ ds }}"},
            execution_timeout=timedelta(minutes=30),
        )

        t_register_hive = PythonOperator(
            task_id="register_hive_datalake",
            python_callable=_task_register_hive_datalake,
            op_kwargs={"batch_date": "{{ ds }}"},
        )

        t_load_staging >> t_transform_clean >> t_upload_hdfs_silver >> t_yarn_summary >> t_register_hive

    with TaskGroup(
        group_id="warehouse_quality_and_serving_layer",
        tooltip="Star Schema load, SQL DQ gates, Mart views & Power BI export",
    ) as tg_serve:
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
