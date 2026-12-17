"""Stage 3 & 4: Idempotent Star Schema warehouse loader, SQL DQ gate runner, and Data Mart refresher."""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Dict

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import DATA_PROCESSED_DIR, OFFICIAL_14_KHANS, SQL_DIR, create_db_engine, get_batch_dir

logger = logging.getLogger(__name__)


def _ensure_warehouse_columns(conn) -> None:
    """Idempotently add newer location/fact columns only when missing (safe for non-owner etl_writer)."""
    expected = {
        ("dim_location", "latitude"): "NUMERIC(9, 6)",
        ("dim_location", "longitude"): "NUMERIC(9, 6)",
        ("dim_location", "benchmark_median_usd"): "NUMERIC(10, 2)",
        ("fact_rental_listings", "listing_title"): "TEXT",
        ("fact_rental_listings", "image_url"): "TEXT",
    }
    try:
        rows = conn.execute(
            text(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'dw'
                  AND table_name IN ('dim_location', 'fact_rental_listings');
                """
            )
        ).fetchall()
        existing = {(str(r[0]), str(r[1])) for r in rows}
    except Exception:
        existing = set()

    for (table_name, col_name), col_type in expected.items():
        if (table_name, col_name) not in existing:
            conn.execute(text(f"ALTER TABLE dw.{table_name} ADD COLUMN IF NOT EXISTS {col_name} {col_type};"))


def _upsert_dimensions(conn, df: pd.DataFrame) -> Dict[str, Dict]:
    """Idempotently batch-upsert all 4 dimension tables and return lookup key maps."""
    # 1. dim_location (14 official Phnom Penh Khans)
    loc_rows = [
        {
            "district_khan": khan,
            "urban_zone": meta["urban_zone"],
            "distance_to_cadt_km": meta["distance_to_cadt_km"],
            "latitude": meta["latitude"],
            "longitude": meta["longitude"],
            "benchmark_median_usd": meta["benchmark_median_usd"],
        }
        for khan, meta in OFFICIAL_14_KHANS.items()
    ]
    if loc_rows:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_location (
                    district_khan, urban_zone, distance_to_cadt_km,
                    latitude, longitude, benchmark_median_usd
                )
                VALUES (
                    :district_khan, :urban_zone, :distance_to_cadt_km,
                    :latitude, :longitude, :benchmark_median_usd
                )
                ON CONFLICT (district_khan) DO UPDATE
                SET urban_zone           = EXCLUDED.urban_zone,
                    distance_to_cadt_km  = EXCLUDED.distance_to_cadt_km,
                    latitude             = EXCLUDED.latitude,
                    longitude            = EXCLUDED.longitude,
                    benchmark_median_usd = EXCLUDED.benchmark_median_usd;
                """
            ),
            loc_rows,
        )

    # 2. dim_property_type
    prop_rows = [
        {"property_category": pt, "furnishing_status": fs}
        for pt, fs in df[["property_type", "furnishing_status"]].drop_duplicates().itertuples(index=False, name=None)
    ]
    if prop_rows:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_property_type (property_category, furnishing_status)
                VALUES (:property_category, :furnishing_status)
                ON CONFLICT (property_category, furnishing_status) DO NOTHING;
                """
            ),
            prop_rows,
        )

    # 3. dim_date
    unique_dates = pd.to_datetime(df["listing_date"]).dt.date.dropna().unique()
    date_rows = [
        {
            "date_key": int(d.strftime("%Y%m%d")),
            "full_date": d,
            "day_of_week": datetime(d.year, d.month, d.day).strftime("%A"),
            "month_name": datetime(d.year, d.month, d.day).strftime("%B"),
            "quarter": f"Q{(d.month - 1) // 3 + 1}",
            "year": d.year,
        }
        for d in unique_dates
    ]
    if date_rows:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_date (date_key, full_date, day_of_week, month_name, quarter, year)
                VALUES (:date_key, :full_date, :day_of_week, :month_name, :quarter, :year)
                ON CONFLICT (date_key) DO NOTHING;
                """
            ),
            date_rows,
        )

    # 4. dim_source
    src_rows = df[["source_name", "source_type"]].drop_duplicates().to_dict("records")
    if src_rows:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_source (source_name, source_type)
                VALUES (:source_name, :source_type)
                ON CONFLICT (source_name) DO UPDATE
                SET source_type = EXCLUDED.source_type;
                """
            ),
            src_rows,
        )

    loc_map = {
        row[0]: row[1]
        for row in conn.execute(text("SELECT district_khan, location_key FROM dw.dim_location;"))
    }
    prop_map = {
        (row[0], row[1]): row[2]
        for row in conn.execute(
            text("SELECT property_category, furnishing_status, property_type_key FROM dw.dim_property_type;")
        )
    }
    src_map = {
        row[0]: row[1]
        for row in conn.execute(text("SELECT source_name, source_key FROM dw.dim_source;"))
    }
    return {"location": loc_map, "property_type": prop_map, "source": src_map}


def load_star_schema(
    batch_date: str | None = None,
    engine: Engine | None = None,
) -> int:
    """Idempotently load cleaned listings into dw.dim_* and dw.fact_rental_listings."""
    run_date = batch_date or date.today().isoformat()
    clean_csv = get_batch_dir(run_date, base_dir=DATA_PROCESSED_DIR) / "clean_rental_listings.csv"
    if not clean_csv.exists():
        clean_csv = DATA_PROCESSED_DIR / "clean_rental_listings_latest.csv"
    if not clean_csv.exists():
        raise FileNotFoundError(f"Cleaned dataset not found for batch {run_date}")

    df = pd.read_csv(clean_csv)
    if df.empty:
        logger.warning("Cleaned dataset is empty; skipping warehouse load.")
        return 0

    owns_engine = engine is None
    db_engine = engine or create_db_engine(role="etl")

    upsert_fact_sql = text(
        """
        INSERT INTO dw.fact_rental_listings (
            listing_hash,
            location_key,
            property_type_key,
            date_key,
            source_key,
            monthly_rent_usd,
            monthly_rent_capped,
            area_sqm,
            price_per_sqm,
            bedrooms,
            is_outlier,
            z_score,
            affordability_tier,
            listing_title,
            image_url,
            amenities_text,
            has_wifi,
            has_aircon,
            has_parking,
            has_security,
            commute_minutes,
            satisfaction_rating,
            updated_at
        )
        VALUES (
            :listing_hash,
            :location_key,
            :property_type_key,
            :date_key,
            :source_key,
            :monthly_rent_usd,
            :monthly_rent_capped,
            :area_sqm,
            :price_per_sqm,
            :bedrooms,
            :is_outlier,
            :z_score,
            :affordability_tier,
            :listing_title,
            :image_url,
            :amenities_text,
            :has_wifi,
            :has_aircon,
            :has_parking,
            :has_security,
            :commute_minutes,
            :satisfaction_rating,
            NOW()
        )
        ON CONFLICT (listing_hash) DO UPDATE
        SET location_key        = EXCLUDED.location_key,
            property_type_key   = EXCLUDED.property_type_key,
            date_key            = EXCLUDED.date_key,
            source_key          = EXCLUDED.source_key,
            monthly_rent_usd    = EXCLUDED.monthly_rent_usd,
            monthly_rent_capped = EXCLUDED.monthly_rent_capped,
            area_sqm            = EXCLUDED.area_sqm,
            price_per_sqm       = EXCLUDED.price_per_sqm,
            bedrooms            = EXCLUDED.bedrooms,
            is_outlier          = EXCLUDED.is_outlier,
            z_score             = EXCLUDED.z_score,
            affordability_tier  = EXCLUDED.affordability_tier,
            listing_title       = EXCLUDED.listing_title,
            image_url           = EXCLUDED.image_url,
            amenities_text      = EXCLUDED.amenities_text,
            has_wifi            = EXCLUDED.has_wifi,
            has_aircon          = EXCLUDED.has_aircon,
            has_parking         = EXCLUDED.has_parking,
            has_security        = EXCLUDED.has_security,
            commute_minutes     = EXCLUDED.commute_minutes,
            satisfaction_rating = EXCLUDED.satisfaction_rating,
            updated_at          = NOW();
        """
    )

    parsed_dates = pd.to_datetime(df["listing_date"], errors="coerce").dt.date.tolist()
    has_title = "listing_title" in df.columns
    has_image = "image_url" in df.columns

    try:
        with db_engine.begin() as conn:
            _ensure_warehouse_columns(conn)
            maps = _upsert_dimensions(conn, df)
            records = []
            for row, d_obj in zip(df.itertuples(index=False), parsed_dates):
                if d_obj is None or pd.isna(d_obj):
                    continue
                raw_title = getattr(row, "listing_title", None) if has_title else None
                raw_image = getattr(row, "image_url", None) if has_image else None
                records.append(
                    {
                        "listing_hash": str(row.listing_hash),
                        "location_key": maps["location"][row.district_khan],
                        "property_type_key": maps["property_type"][(row.property_type, row.furnishing_status)],
                        "date_key": int(d_obj.strftime("%Y%m%d")),
                        "source_key": maps["source"][row.source_name],
                        "monthly_rent_usd": float(row.monthly_rent_usd),
                        "monthly_rent_capped": float(row.monthly_rent_capped),
                        "area_sqm": float(row.area_sqm),
                        "price_per_sqm": float(row.price_per_sqm),
                        "bedrooms": int(row.bedrooms),
                        "is_outlier": bool(row.is_outlier),
                        "z_score": None if pd.isna(row.z_score) else float(row.z_score),
                        "affordability_tier": str(row.affordability_tier),
                        "listing_title": "" if pd.isna(raw_title) else str(raw_title),
                        "image_url": "" if pd.isna(raw_image) else str(raw_image),
                        "amenities_text": "" if pd.isna(row.amenities_text) else str(row.amenities_text),
                        "has_wifi": bool(row.has_wifi),
                        "has_aircon": bool(row.has_aircon),
                        "has_parking": bool(row.has_parking),
                        "has_security": bool(row.has_security),
                        "commute_minutes": None if pd.isna(row.commute_minutes) else float(row.commute_minutes),
                        "satisfaction_rating": None
                        if pd.isna(row.satisfaction_rating)
                        else int(row.satisfaction_rating),
                    }
                )

            if records:
                conn.execute(upsert_fact_sql, records)
    finally:
        if owns_engine:
            db_engine.dispose()

    logger.info("Idempotently upserted %d rows into dw.fact_rental_listings.", len(records))
    return len(records)


def _record_dq_failure(db_engine: Engine, message: str) -> None:
    """Persist a FAILED DQ audit entry in its own transaction after the DQ block rolls back."""
    try:
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS dw.dq_audit_log (
                        audit_id      BIGSERIAL PRIMARY KEY,
                        checked_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        status        VARCHAR(16) NOT NULL,
                        total_rows    BIGINT NOT NULL DEFAULT 0,
                        outlier_rows  BIGINT NOT NULL DEFAULT 0,
                        message       TEXT NOT NULL
                    );
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO dw.dq_audit_log (status, message)
                    VALUES ('FAILED', :message);
                    """
                ),
                {"message": message[:1000]},
            )
    except Exception as log_exc:
        logger.warning("Could not write FAILED record to dw.dq_audit_log: %s", log_exc)


def run_data_quality_checks(engine: Engine | None = None, sql_path: Path | None = None) -> None:
    """Execute automated SQL data quality assertions (sql/03_data_quality.sql)."""
    owns_engine = engine is None
    db_engine = engine or create_db_engine(role="etl")
    dq_file = sql_path or (SQL_DIR / "03_data_quality.sql")
    sql_body = dq_file.read_text(encoding="utf-8")

    try:
        try:
            with db_engine.begin() as conn:
                conn.execute(text(sql_body))
        except Exception as exc:
            _record_dq_failure(db_engine, str(exc))
            raise
    finally:
        if owns_engine:
            db_engine.dispose()
    logger.info("Automated SQL Data Quality assertions PASSED.")


MART_MATERIALIZED_VIEWS = (
    "mart.vw_district_rent_summary",
    "mart.vw_property_type_summary",
    "mart.vw_student_budget_vs_supply",
)


def refresh_reporting_views(engine: Engine | None = None) -> None:
    """Refresh all reporting materialized views using separate transactions to avoid aborted-tx errors.

    Tries REFRESH MATERIALIZED VIEW CONCURRENTLY first (non-blocking for readers), falls back
    to standard REFRESH (e.g. if initially unpopulated), and recreates via 04_reporting_views.sql
    in a fresh transaction if any view is missing.
    """
    owns_engine = engine is None
    db_engine = engine or create_db_engine(role="etl")
    views_sql = (SQL_DIR / "04_reporting_views.sql").read_text(encoding="utf-8")

    needs_recreate = False
    try:
        for view_name in MART_MATERIALIZED_VIEWS:
            try:
                with db_engine.begin() as conn:
                    conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view_name};"))
            except Exception as conc_exc:
                logger.info("Concurrent refresh unavailable for %s (%s); trying standard refresh.", view_name, conc_exc)
                try:
                    with db_engine.begin() as conn:
                        conn.execute(text(f"REFRESH MATERIALIZED VIEW {view_name};"))
                except Exception as std_exc:
                    logger.warning("Standard refresh failed for %s (%s); will recreate mart views.", view_name, std_exc)
                    needs_recreate = True
                    break

        if needs_recreate:
            with db_engine.begin() as conn:
                conn.execute(text(views_sql))
    finally:
        if owns_engine:
            db_engine.dispose()
    logger.info("Refreshed reporting Data Mart materialized views (recreated=%s).", needs_recreate)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    loaded = load_star_schema()
    run_data_quality_checks()
    refresh_reporting_views()
    print(f"Warehouse load, DQ checks, and Data Mart refresh succeeded ({loaded} rows).")
