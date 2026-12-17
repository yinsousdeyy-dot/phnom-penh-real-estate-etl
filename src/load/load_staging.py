"""Bulk-load untouched raw scraped web listings CSV snapshot into PostgreSQL staging."""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Dict

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import create_db_engine, get_batch_dir

logger = logging.getLogger(__name__)

STG_WEB_COLS = [
    "batch_date",
    "data_source",
    "source_portal",
    "raw_title",
    "raw_price",
    "raw_location",
    "raw_property_type",
    "raw_bedrooms",
    "raw_area_sqm",
    "raw_furnishing",
    "raw_listing_date",
    "raw_amenities",
    "raw_extra_contact",
    "image_url",
    "ingestion_timestamp",
]


def load_raw_files_to_staging(
    batch_date: str | None = None,
    engine: Engine | None = None,
) -> Dict[str, int]:
    """Truncate staging.stg_web_listings and bulk-load raw web_listings.csv."""
    run_date = batch_date or date.today().isoformat()
    batch_dir = get_batch_dir(run_date)
    web_csv = batch_dir / "web_listings.csv"

    if not web_csv.exists():
        raise FileNotFoundError(f"Missing raw web listings file: {web_csv}")

    ingested_ts = datetime.now(timezone.utc)

    df_web = pd.read_csv(web_csv, dtype=str)
    df_web["batch_date"] = run_date
    df_web["ingestion_timestamp"] = ingested_ts
    for col in STG_WEB_COLS:
        if col not in df_web.columns:
            df_web[col] = None
    df_web = df_web[STG_WEB_COLS]

    owns_engine = engine is None
    db_engine = engine or create_db_engine(role="etl")
    try:
        # Keep TRUNCATE and bulk INSERT inside one transaction so a failed load
        # never leaves staging.stg_web_listings empty.
        with db_engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE staging.stg_web_listings RESTART IDENTITY;"))
            df_web.to_sql(
                "stg_web_listings",
                conn,
                schema="staging",
                if_exists="append",
                index=False,
                method="multi",
                chunksize=500,
            )
    finally:
        if owns_engine:
            db_engine.dispose()

    counts = {"stg_web_listings": len(df_web)}
    logger.info("Loaded staging table for batch %s: %s", run_date, counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    res = load_raw_files_to_staging()
    print("Staging load complete:", res)
