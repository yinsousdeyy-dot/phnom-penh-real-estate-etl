"""Read-only Star Schema loader for Streamlit (PostgreSQL Mart/DW first, Power BI CSV fallback).

Strictly serves Secondary Live Web Scraped data (never synthetic/sample data).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict

import pandas as pd
from sqlalchemy import create_engine, text

from src.config import DATA_POWERBI_DIR, get_database_url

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


def _load_from_postgres() -> WarehouseDataset | None:
    """Attempt read-only query against PostgreSQL Star Schema & Data Mart."""
    for role in ("viz", "admin"):
        try:
            engine = create_engine(get_database_url(role=role), connect_args={"connect_timeout": 2})
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
                district_summary = pd.read_sql("SELECT * FROM mart.vw_district_rent_summary;", conn)
                property_summary = pd.read_sql("SELECT * FROM mart.vw_property_type_summary;", conn)
                if role == "admin":
                    fact_df = pd.read_sql(
                        """
                        SELECT
                            f.listing_key, f.listing_hash,
                            l.district_khan, l.urban_zone, l.distance_to_cadt_km,
                            l.latitude, l.longitude, l.benchmark_median_usd,
                            p.property_category AS property_type, p.furnishing_status,
                            d.full_date AS listing_date, d.day_of_week, d.month_name, d.quarter, d.year,
                            s.source_name, s.source_type,
                            f.monthly_rent_usd, f.monthly_rent_capped, f.area_sqm,
                            f.price_per_sqm, f.bedrooms, f.is_outlier, f.z_score,
                            f.affordability_tier, f.listing_title, f.image_url,
                            f.amenities_text, f.has_wifi, f.has_aircon, f.has_parking, f.has_security
                        FROM dw.fact_rental_listings f
                        JOIN dw.dim_location l ON f.location_key = l.location_key
                        JOIN dw.dim_property_type p ON f.property_type_key = p.property_type_key
                        JOIN dw.dim_date d ON f.date_key = d.date_key
                        JOIN dw.dim_source s ON f.source_key = s.source_key
                        WHERE s.source_type = 'Secondary Web Scrape';
                        """,
                        conn,
                    )
                    dim_location = pd.read_sql("SELECT * FROM dw.dim_location;", conn)
                    dim_property_type = pd.read_sql("SELECT * FROM dw.dim_property_type;", conn)
                    dim_date = pd.read_sql("SELECT * FROM dw.dim_date;", conn)
                    dim_source = pd.read_sql("SELECT * FROM dw.dim_source;", conn)
                    if not fact_df.empty:
                        return WarehouseDataset(
                            fact_df=fact_df,
                            district_summary=district_summary,
                            property_summary=property_summary,
                            dim_location=dim_location,
                            dim_property_type=dim_property_type,
                            dim_date=dim_date,
                            dim_source=dim_source,
                            source_backend="PostgreSQL Star Schema (Live)",
                        )
        except Exception:
            continue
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
            f"Missing Star Schema tables in {DATA_POWERBI_DIR}: {missing}. "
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
        raise ValueError("No Secondary Web Scrape records found in Star Schema destination.")

    return WarehouseDataset(
        fact_df=joined,
        district_summary=district_summary,
        property_summary=property_summary,
        dim_location=dim_location,
        dim_property_type=dim_property_type,
        dim_date=dim_date,
        dim_source=dim_source,
        source_backend="Star Schema Warehouse Files (Live Scraped Portals)",
    )


def load_warehouse_dataset() -> WarehouseDataset:
    """Load the live Secondary Web Scrape Star Schema dataset."""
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
