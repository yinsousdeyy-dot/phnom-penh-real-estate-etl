"""Local / Ubuntu Server CLI runner to execute all secondary-source ETL stages end-to-end."""

from __future__ import annotations

import argparse
import logging
from datetime import date

from src.config import ENABLE_HADOOP_HIVE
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


def run_end_to_end(
    batch_date: str,
    skip_db: bool = False,
    skip_scrape: bool = False,
    with_hadoop_hive: bool = ENABLE_HADOOP_HIVE,
) -> None:
    logger.info(
        "=== Starting Phnom Penh Real Estate Secondary-Source ETL "
        "(batch=%s, skip_db=%s, skip_scrape=%s, hadoop_hive=%s) ===",
        batch_date,
        skip_db,
        skip_scrape,
        with_hadoop_hive,
    )

    # Layer 1: Extract, Validate & Archive Raw Live Web Scrape (HDFS Bronze)
    if not skip_scrape:
        web_csv = extract_web_listings(batch_date=batch_date, mode="live")
        validate_raw_extract(web_csv)

    if with_hadoop_hive:
        upload_raw_web_to_hdfs(batch_date=batch_date)

    if skip_db:
        df_clean, out_path = run_transform_pipeline(batch_date=batch_date, use_db=False)
        if with_hadoop_hive:
            upload_clean_to_hdfs(batch_date=batch_date)
            yarn_res = run_yarn_district_summary_job(batch_date=batch_date)
            register_hive_datalake(batch_date=batch_date, include_gold=(yarn_res.get("status") == "SUCCEEDED"))
        bi_paths = export_star_schema_files(batch_date=batch_date, df_clean=df_clean)
        logger.info(
            "Offline dry-run complete! Clean rows=%d, Outliers=%d, CSV=%s, PowerBI tables=%d",
            len(df_clean),
            int(df_clean["is_outlier"].sum()),
            out_path,
            len(bi_paths),
        )
        return

    # Layer 2: Staging, Transformation & Data Lake (HDFS Silver + YARN + Hive)
    load_raw_files_to_staging(batch_date=batch_date)
    df_clean, _ = run_transform_pipeline(batch_date=batch_date, use_db=True)

    if with_hadoop_hive:
        upload_clean_to_hdfs(batch_date=batch_date)
        yarn_res = run_yarn_district_summary_job(batch_date=batch_date)
        register_hive_datalake(batch_date=batch_date, include_gold=(yarn_res.get("status") == "SUCCEEDED"))

    # Layer 3: Star Schema Warehouse, DQ Gates, Reporting Marts & Power BI Export
    load_star_schema(batch_date=batch_date)
    run_data_quality_checks()
    refresh_reporting_views()
    export_star_schema_files(batch_date=batch_date, df_clean=df_clean)
    logger.info("=== End-to-End PostgreSQL Secondary-Source ETL Pipeline SUCCEEDED ===")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phnom Penh Real Estate live secondary-source ETL pipeline.")
    parser.add_argument("--batch-date", default=date.today().isoformat(), help="Batch date (YYYY-MM-DD)")
    parser.add_argument("--skip-db", action="store_true", help="Run transform + Power BI export locally without PostgreSQL")
    parser.add_argument("--skip-scrape", action="store_true", help="Reuse existing data/raw/YYYY-MM-DD/web_listings.csv")
    parser.add_argument(
        "--with-hadoop-hive",
        action="store_true",
        default=ENABLE_HADOOP_HIVE,
        help="Push Bronze/Silver CSVs to Hadoop HDFS, run YARN MapReduce & register Apache Hive partitions",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_end_to_end(
        batch_date=args.batch_date,
        skip_db=args.skip_db,
        skip_scrape=args.skip_scrape,
        with_hadoop_hive=args.with_hadoop_hive,
    )


if __name__ == "__main__":
    main()
