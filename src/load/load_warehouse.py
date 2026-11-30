"""Stage 3 & 4: Idempotent Star Schema warehouse loader, SQL DQ gate runner, and Data Mart refresher."""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Dict

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from src.config import DATA_PROCESSED_DIR, OFFICIAL_14_KHANS, SQL_DIR, get_batch_dir, get_database_url

logger = logging.getLogger(__name__)


def _ensure_warehouse_columns(conn) -> None:
    """Idempotently add newer location/fact columns if running against an older initialized DB."""
    conn.execute(
        text(
            """
            ALTER TABLE dw.dim_location ADD COLUMN IF NOT EXISTS latitude NUMERIC(9, 6);
            ALTER TABLE dw.dim_location ADD COLUMN IF NOT EXISTS longitude NUMERIC(9, 6);
            ALTER TABLE dw.dim_location ADD COLUMN IF NOT EXISTS benchmark_median_usd NUMERIC(10, 2);
            ALTER TABLE dw.fact_rental_listings ADD COLUMN IF NOT EXISTS listing_title TEXT;
            ALTER TABLE dw.fact_rental_listings ADD COLUMN IF NOT EXISTS image_url TEXT;
            """
        )
    )


def _upsert_dimensions(conn, df: pd.DataFrame) -> Dict[str, Dict]:
    """Idempotently upsert all 4 dimension tables and return lookup key maps."""
    # 1. dim_location (14 official Phnom Penh Khans)
    for khan, meta in OFFICIAL_14_KHANS.items():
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
            {
                "district_khan": khan,
                "urban_zone": meta["urban_zone"],
                "distance_to_cadt_km": meta["distance_to_cadt_km"],
                "latitude": meta["latitude"],
                "longitude": meta["longitude"],
                "benchmark_median_usd": meta["benchmark_median_usd"],
            },
        )

    # 2. dim_property_type
    prop_pairs = df[["property_type", "furnishing_status"]].drop_duplicates().to_dict("records")
    for pair in prop_pairs:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_property_type (property_category, furnishing_status)
                VALUES (:property_category, :furnishing_status)
                ON CONFLICT (property_category, furnishing_status) DO NOTHING;
                """
            ),
            {
                "property_category": pair["property_type"],
                "furnishing_status": pair["furnishing_status"],
            },
        )

    # 3. dim_date
    unique_dates = pd.to_datetime(df["listing_date"]).dt.date.dropna().unique()
    for d in unique_dates:
        dt = datetime(d.year, d.month, d.day)
        quarter = f"Q{(d.month - 1) // 3 + 1}"
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_date (date_key, full_date, day_of_week, month_name, quarter, year)
                VALUES (:date_key, :full_date, :day_of_week, :month_name, :quarter, :year)
                ON CONFLICT (date_key) DO NOTHING;
                """
            ),
            {
                "date_key": int(d.strftime("%Y%m%d")),
                "full_date": d,
                "day_of_week": dt.strftime("%A"),
                "month_name": dt.strftime("%B"),
                "quarter": quarter,
                "year": d.year,
            },
        )

    # 4. dim_source
    src_pairs = df[["source_name", "source_type"]].drop_duplicates().to_dict("records")
    for pair in src_pairs:
        conn.execute(
            text(
                """
                INSERT INTO dw.dim_source (source_name, source_type)
                VALUES (:source_name, :source_type)
                ON CONFLICT (source_name) DO UPDATE
                SET source_type = EXCLUDED.source_type;
                """
            ),
            pair,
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

    db_engine = engine or create_engine(get_database_url(role="admin"))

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

    with db_engine.begin() as conn:
        _ensure_warehouse_columns(conn)
        maps = _upsert_dimensions(conn, df)
        records = []
        for _, row in df.iterrows():
            d_obj = pd.to_datetime(row["listing_date"]).date()
            records.append(
                {
                    "listing_hash": str(row["listing_hash"]),
                    "location_key": maps["location"][row["district_khan"]],
                    "property_type_key": maps["property_type"][(row["property_type"], row["furnishing_status"])],
                    "date_key": int(d_obj.strftime("%Y%m%d")),
                    "source_key": maps["source"][row["source_name"]],
                    "monthly_rent_usd": float(row["monthly_rent_usd"]),
                    "monthly_rent_capped": float(row["monthly_rent_capped"]),
                    "area_sqm": float(row["area_sqm"]),
                    "price_per_sqm": float(row["price_per_sqm"]),
                    "bedrooms": int(row["bedrooms"]),
                    "is_outlier": bool(row["is_outlier"]),
                    "z_score": None if pd.isna(row["z_score"]) else float(row["z_score"]),
                    "affordability_tier": str(row["affordability_tier"]),
                    "listing_title": "" if pd.isna(row.get("listing_title")) else str(row.get("listing_title")),
                    "image_url": "" if pd.isna(row.get("image_url")) else str(row.get("image_url")),
                    "amenities_text": "" if pd.isna(row["amenities_text"]) else str(row["amenities_text"]),
                    "has_wifi": bool(row["has_wifi"]),
                    "has_aircon": bool(row["has_aircon"]),
                    "has_parking": bool(row["has_parking"]),
                    "has_security": bool(row["has_security"]),
                    "commute_minutes": None if pd.isna(row["commute_minutes"]) else float(row["commute_minutes"]),
                    "satisfaction_rating": None
                    if pd.isna(row["satisfaction_rating"])
                    else int(row["satisfaction_rating"]),
                }
            )

        conn.execute(upsert_fact_sql, records)

    logger.info("Idempotently upserted %d rows into dw.fact_rental_listings.", len(records))
    return len(records)


def run_data_quality_checks(engine: Engine | None = None, sql_path: Path | None = None) -> None:
    """Execute automated SQL data quality assertions (sql/03_data_quality.sql)."""
    db_engine = engine or create_engine(get_database_url(role="admin"))
    dq_file = sql_path or (SQL_DIR / "03_data_quality.sql")
    sql_body = dq_file.read_text(encoding="utf-8")

    with db_engine.begin() as conn:
        conn.execute(text(sql_body))
    logger.info("Automated SQL Data Quality assertions PASSED.")


def refresh_reporting_views(engine: Engine | None = None) -> None:
    """Refresh all reporting materialized views in the mart schema."""
    db_engine = engine or create_engine(get_database_url(role="admin"))
    views_sql = (SQL_DIR / "04_reporting_views.sql").read_text(encoding="utf-8")
    with db_engine.begin() as conn:
        try:
            conn.execute(text("REFRESH MATERIALIZED VIEW mart.vw_district_rent_summary;"))
            conn.execute(text("REFRESH MATERIALIZED VIEW mart.vw_property_type_summary;"))
            conn.execute(text("REFRESH MATERIALIZED VIEW mart.vw_student_budget_vs_supply;"))
        except Exception:
            conn.execute(text(views_sql))
    logger.info("Refreshed reporting Data Mart materialized views.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    loaded = load_star_schema()
    run_data_quality_checks()
    refresh_reporting_views()
    print(f"Warehouse load, DQ checks, and Data Mart refresh succeeded ({loaded} rows).")
