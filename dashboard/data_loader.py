"""Read-only Star Schema loader for Streamlit (Cloud Secrets / PostgreSQL / Power BI CSV).

Works seamlessly both locally (PostgreSQL or data/powerbi/*.csv) and on Streamlit
Community Cloud (st.secrets["DATABASE_URL"] if configured, otherwise data/powerbi/*.csv).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Dict

import pandas as pd

from src.config import DATA_POWERBI_DIR, create_db_engine, get_database_url

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WarehouseDataset:
    fact_df: pd.DataFrame
    district_summary: pd.DataFrame
    property_summary: pd.DataFrame
    dim_location: pd.DataFrame
    dim_property_type: pd.DataFrame
    dim_date: pd.DataFrame
    dim_source: pd.DataFrame
    source_backend: str


def _get_streamlit_secret_db_url() -> str | None:
    """Safely read optional DATABASE_URL from Streamlit Cloud Secrets without failing locally."""
    try:
        import streamlit as st

        if "DATABASE_URL" in st.secrets:
            return str(st.secrets["DATABASE_URL"]).strip() or None
    except Exception:
        return None
    return None


def _candidate_db_urls() -> list[tuple[str, str]]:
    """Return candidate PostgreSQL connection URLs when configured; skip slow retries on Cloud."""
    pref = os.getenv("DATA_SOURCE_PREFERENCE", "auto").strip().lower()
    if pref == "powerbi_files":
        return []

    secret_url = _get_streamlit_secret_db_url()
    if secret_url:
        return [("secret", secret_url)]

    # On Streamlit Community Cloud (no local .env & no explicit POSTGRES_HOST), go straight to CSVs
    if not os.getenv("POSTGRES_HOST"):
        return []

    return [("viz", get_database_url(role="viz"))]


def _load_from_postgres() -> WarehouseDataset | None:
    """Attempt read-only query against PostgreSQL Data Mart (mart.*) via viz_reader if reachable."""
    candidates = _candidate_db_urls()
    if not candidates:
        return None

    try:
        from sqlalchemy import text
    except ImportError:
        return None

    for role_label, db_url in candidates:
        engine = None
        try:
            engine = create_db_engine(url=db_url, connect_timeout=2)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
                district_summary = pd.read_sql("SELECT * FROM mart.vw_district_rent_summary;", conn)
                property_summary = pd.read_sql("SELECT * FROM mart.vw_property_type_summary;", conn)
                fact_df = pd.read_sql(
                    """
                    SELECT
                        listing_key, listing_hash,
                        district_khan, urban_zone, distance_to_cadt_km,
                        latitude, longitude, benchmark_median_usd,
                        property_type, furnishing_status,
                        listing_date, day_of_week, month_name, quarter, year,
                        source_name, source_type,
                        monthly_rent_usd, monthly_rent_capped, area_sqm,
                        price_per_sqm, bedrooms, is_outlier, z_score,
                        affordability_tier, listing_title, image_url,
                        amenities_text, has_wifi, has_aircon, has_parking, has_security
                    FROM mart.vw_rental_listings
                    WHERE source_type = 'Secondary Web Scrape';
                    """,
                    conn,
                )
                dim_location = pd.read_sql("SELECT * FROM mart.vw_dim_location;", conn)
                dim_property_type = pd.read_sql("SELECT * FROM mart.vw_dim_property_type;", conn)
                dim_date = pd.read_sql("SELECT * FROM mart.vw_dim_date;", conn)
                dim_source = pd.read_sql("SELECT * FROM mart.vw_dim_source;", conn)
                if not fact_df.empty:
                    return WarehouseDataset(
                        fact_df=fact_df,
                        district_summary=district_summary,
                        property_summary=property_summary,
                        dim_location=dim_location,
                        dim_property_type=dim_property_type,
                        dim_date=dim_date,
                        dim_source=dim_source,
                        source_backend="PostgreSQL Warehouse",
                    )
        except Exception as exc:
            logger.info(
                "PostgreSQL (%s) unavailable or missing mart views (%s); falling back to CSV snapshot.",
                role_label,
                exc.__class__.__name__,
            )
            continue
        finally:
            if engine is not None:
                engine.dispose()
    return None


def _load_from_powerbi_star_schema() -> WarehouseDataset:
    """Load relational Star Schema CSV tables from `data/powerbi/`."""
    required = [
        "fact_rental_listings.csv",
        "dim_location.csv",
        "dim_property_type.csv",
        "dim_date.csv",
        "dim_source.csv",
        "vw_district_rent_summary.csv",
        "vw_property_type_summary.csv",
    ]
    missing = [name for name in required if not (DATA_POWERBI_DIR / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing data files in {DATA_POWERBI_DIR}: {missing}. "
            "Run `python -m src.load.run_pipeline --skip-db --skip-scrape` first."
        )

    fact = pd.read_csv(DATA_POWERBI_DIR / "fact_rental_listings.csv")
    dim_location = pd.read_csv(DATA_POWERBI_DIR / "dim_location.csv")
    dim_property_type = pd.read_csv(DATA_POWERBI_DIR / "dim_property_type.csv")
    dim_date = pd.read_csv(DATA_POWERBI_DIR / "dim_date.csv")
    dim_source = pd.read_csv(DATA_POWERBI_DIR / "dim_source.csv")
    district_summary = pd.read_csv(DATA_POWERBI_DIR / "vw_district_rent_summary.csv")
    property_summary = pd.read_csv(DATA_POWERBI_DIR / "vw_property_type_summary.csv")

    joined = (
        fact.merge(dim_location, on="location_key", how="left")
        .merge(dim_property_type, on="property_type_key", how="left")
        .merge(dim_date, on="date_key", how="left")
        .merge(dim_source, on="source_key", how="left")
        .rename(columns={"property_category": "property_type", "full_date": "listing_date"})
    )
    joined = joined[joined["source_type"] == "Secondary Web Scrape"].reset_index(drop=True)
    if joined.empty:
        raise ValueError("No Secondary Web Scrape records found in data/powerbi/.")

    return WarehouseDataset(
        fact_df=joined,
        district_summary=district_summary,
        property_summary=property_summary,
        dim_location=dim_location,
        dim_property_type=dim_property_type,
        dim_date=dim_date,
        dim_source=dim_source,
        source_backend="Verified Market Snapshot",
    )


def load_warehouse_dataset() -> WarehouseDataset:
    """Load the live rental market Star Schema dataset."""
    pg_data = _load_from_postgres()
    if pg_data is not None:
        return pg_data
    return _load_from_powerbi_star_schema()


def get_powerbi_table_dict(ds: WarehouseDataset) -> Dict[str, pd.DataFrame]:
    """Return dictionary of all Star Schema & Mart tables for inspection/download."""
    return {
        "fact_rental_listings": ds.fact_df,
        "dim_location": ds.dim_location,
        "dim_property_type": ds.dim_property_type,
        "dim_date": ds.dim_date,
        "dim_source": ds.dim_source,
        "vw_district_rent_summary": ds.district_summary,
        "vw_property_type_summary": ds.property_summary,
    }
