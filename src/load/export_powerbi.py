"""Export Star Schema Dimension, Fact, and Data Mart tables to clean Power BI-ready CSV files.

Creates relational Star Schema CSV files in `data/powerbi/` with deterministic surrogate keys:
  - dim_location.csv          (14 Phnom Penh Khans, coordinates, CADT distance, benchmark rent)
  - dim_property_type.csv     (property_category, furnishing_status)
  - dim_date.csv              (date_key YYYYMMDD, full_date, day_of_week, month_name, quarter, year)
  - dim_source.csv            (source_name, source_type)
  - fact_rental_listings.csv  (fact metrics + foreign keys + listing_title + image_url)
  - vw_district_rent_summary.csv
  - vw_property_type_summary.csv
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Dict

import pandas as pd

from src.config import DATA_POWERBI_DIR, DATA_PROCESSED_DIR, OFFICIAL_14_KHANS
from src.transform.quality_rules import safe_write_csv

logger = logging.getLogger(__name__)


def build_star_schema_tables(df_clean: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Build relational Star Schema DataFrames from the cleaned rental listings DataFrame."""
    if df_clean.empty:
        raise ValueError("Cannot build Star Schema tables from an empty cleaned DataFrame.")

    work = df_clean.copy()

    # 1. dim_location (always contains all 14 official Phnom Penh Khans)
    sorted_khans = sorted(OFFICIAL_14_KHANS.keys())
    dim_location = pd.DataFrame(
        [
            {
                "location_key": idx + 1,
                "district_khan": khan,
                "urban_zone": OFFICIAL_14_KHANS[khan]["urban_zone"],
                "distance_to_cadt_km": OFFICIAL_14_KHANS[khan]["distance_to_cadt_km"],
                "latitude": OFFICIAL_14_KHANS[khan]["latitude"],
                "longitude": OFFICIAL_14_KHANS[khan]["longitude"],
                "benchmark_median_usd": OFFICIAL_14_KHANS[khan]["benchmark_median_usd"],
            }
            for idx, khan in enumerate(sorted_khans)
        ]
    )
    loc_key_map = dict(zip(dim_location["district_khan"], dim_location["location_key"]))

    # 2. dim_property_type
    prop_combos = (
        work[["property_type", "furnishing_status"]]
        .drop_duplicates()
        .sort_values(by=["property_type", "furnishing_status"])
        .reset_index(drop=True)
    )
    dim_property_type = pd.DataFrame(
        {
            "property_type_key": range(1, len(prop_combos) + 1),
            "property_category": prop_combos["property_type"],
            "furnishing_status": prop_combos["furnishing_status"],
        }
    )
    prop_key_map = {
        (row["property_category"], row["furnishing_status"]): int(row["property_type_key"])
        for _, row in dim_property_type.iterrows()
    }

    # 3. dim_date
    parsed_dates = pd.to_datetime(work["listing_date"]).dt.date
    unique_dates = sorted(parsed_dates.dropna().unique())
    dim_date = pd.DataFrame(
        [
            {
                "date_key": int(d.strftime("%Y%m%d")),
                "full_date": d.isoformat(),
                "day_of_week": datetime(d.year, d.month, d.day).strftime("%A"),
                "month_name": datetime(d.year, d.month, d.day).strftime("%B"),
                "quarter": f"Q{(d.month - 1) // 3 + 1}",
                "year": d.year,
            }
            for d in unique_dates
        ]
    )

    # 4. dim_source
    src_combos = (
        work[["source_name", "source_type"]]
        .drop_duplicates()
        .sort_values(by=["source_name"])
        .reset_index(drop=True)
    )
    dim_source = pd.DataFrame(
        {
            "source_key": range(1, len(src_combos) + 1),
            "source_name": src_combos["source_name"],
            "source_type": src_combos["source_type"],
        }
    )
    src_key_map = dict(zip(dim_source["source_name"], dim_source["source_key"]))

    # 5. fact_rental_listings
    fact_rental_listings = pd.DataFrame(
        {
            "listing_key": range(1, len(work) + 1),
            "listing_hash": work["listing_hash"].astype(str),
            "location_key": work["district_khan"].map(loc_key_map).astype(int),
            "property_type_key": [
                prop_key_map[(pt, fs)]
                for pt, fs in zip(work["property_type"], work["furnishing_status"])
            ],
            "date_key": parsed_dates.map(lambda d: int(d.strftime("%Y%m%d"))).astype(int),
            "source_key": work["source_name"].map(src_key_map).astype(int),
            "monthly_rent_usd": work["monthly_rent_usd"].astype(float).round(2),
            "monthly_rent_capped": work["monthly_rent_capped"].astype(float).round(2),
            "area_sqm": work["area_sqm"].astype(float).round(2),
            "price_per_sqm": work["price_per_sqm"].astype(float).round(2),
            "bedrooms": work["bedrooms"].astype(int),
            "is_outlier": work["is_outlier"].astype(bool),
            "z_score": work["z_score"].astype(float).round(4),
            "affordability_tier": work["affordability_tier"].astype(str),
            "listing_title": work.get("listing_title", pd.Series("", index=work.index)).fillna(""),
            "image_url": work.get("image_url", pd.Series("", index=work.index)).fillna(""),
            "amenities_text": work["amenities_text"].fillna(""),
            "has_wifi": work["has_wifi"].astype(bool),
            "has_aircon": work["has_aircon"].astype(bool),
            "has_parking": work["has_parking"].astype(bool),
            "has_security": work["has_security"].astype(bool),
        }
    )

    # 6. Pre-aggregated Mart View 1: vw_district_rent_summary
    merged_loc = fact_rental_listings.merge(dim_location, on="location_key", how="left")
    summary_rows = []
    for khan, grp in merged_loc.groupby("district_khan"):
        q1 = float(grp["monthly_rent_usd"].quantile(0.25))
        med = float(grp["monthly_rent_usd"].quantile(0.50))
        q3 = float(grp["monthly_rent_usd"].quantile(0.75))
        iqr = q3 - q1
        bench = float(grp["benchmark_median_usd"].iloc[0])
        summary_rows.append(
            {
                "district_khan": khan,
                "urban_zone": grp["urban_zone"].iloc[0],
                "distance_to_cadt_km": float(grp["distance_to_cadt_km"].iloc[0]),
                "latitude": float(grp["latitude"].iloc[0]),
                "longitude": float(grp["longitude"].iloc[0]),
                "benchmark_median_usd": round(bench, 2),
                "total_listings": int(len(grp)),
                "typical_listings": int((~grp["is_outlier"]).sum()),
                "outlier_listings": int(grp["is_outlier"].sum()),
                "avg_monthly_rent_usd": round(float(grp["monthly_rent_usd"].mean()), 2),
                "avg_capped_rent_usd": round(float(grp["monthly_rent_capped"].mean()), 2),
                "q1_rent_usd": round(q1, 2),
                "median_rent_usd": round(med, 2),
                "q3_rent_usd": round(q3, 2),
                "iqr_rent_usd": round(iqr, 2),
                "iqr_lower_bound_usd": round(max(0.0, q1 - 1.5 * iqr), 2),
                "iqr_upper_bound_usd": round(q3 + 1.5 * iqr, 2),
                "price_deviation_vs_benchmark_usd": round(med - bench, 2),
                "avg_price_per_sqm": round(float(grp["price_per_sqm"].mean()), 2),
                "avg_area_sqm": round(float(grp["area_sqm"].mean()), 2),
            }
        )
    vw_district_rent_summary = (
        pd.DataFrame(summary_rows)
        .sort_values(by=["total_listings", "district_khan"], ascending=[False, True])
        .reset_index(drop=True)
    )

    # 7. Pre-aggregated Mart View 2: vw_property_type_summary
    merged_full = merged_loc.merge(dim_property_type, on="property_type_key", how="left")
    vw_property_type_summary = (
        merged_full.groupby(
            ["district_khan", "urban_zone", "property_category", "furnishing_status", "affordability_tier"],
            as_index=False,
        )
        .agg(
            listing_count=("listing_key", "count"),
            median_rent_usd=("monthly_rent_usd", "median"),
            avg_rent_usd=("monthly_rent_usd", "mean"),
            avg_area_sqm=("area_sqm", "mean"),
            avg_price_per_sqm=("price_per_sqm", "mean"),
        )
        .sort_values(by=["listing_count", "district_khan"], ascending=[False, True])
        .reset_index(drop=True)
    )
    for col in ["median_rent_usd", "avg_rent_usd", "avg_area_sqm", "avg_price_per_sqm"]:
        vw_property_type_summary[col] = vw_property_type_summary[col].round(2)

    return {
        "dim_location": dim_location,
        "dim_property_type": dim_property_type,
        "dim_date": dim_date,
        "dim_source": dim_source,
        "fact_rental_listings": fact_rental_listings,
        "vw_district_rent_summary": vw_district_rent_summary,
        "vw_property_type_summary": vw_property_type_summary,
    }


def export_star_schema_files(
    batch_date: str | None = None,
    df_clean: pd.DataFrame | None = None,
    output_dir: Path = DATA_POWERBI_DIR,
) -> Dict[str, Path]:
    """Export all 7 Star Schema & Data Mart CSV files to `data/powerbi/`."""
    if df_clean is None:
        run_date = batch_date or date.today().isoformat()
        dated_csv = DATA_PROCESSED_DIR / run_date / "clean_rental_listings.csv"
        latest_csv = DATA_PROCESSED_DIR / "clean_rental_listings_latest.csv"
        if dated_csv.exists():
            source_csv = dated_csv
        elif latest_csv.exists():
            if batch_date is not None:
                logger.warning(
                    "Dated cleaned CSV %s not found; falling back to %s",
                    dated_csv,
                    latest_csv,
                )
            source_csv = latest_csv
        else:
            raise FileNotFoundError(f"Cleaned dataset not found at {dated_csv} or {latest_csv}")
        df_clean = pd.read_csv(source_csv)

    tables = build_star_schema_tables(df_clean)
    output_dir.mkdir(parents=True, exist_ok=True)
    written: Dict[str, Path] = {}
    for table_name, table_df in tables.items():
        written[table_name] = safe_write_csv(table_df, output_dir / f"{table_name}.csv")
        logger.info("Exported Power BI table %s (%d rows) -> %s", table_name, len(table_df), written[table_name])

    return written


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    paths = export_star_schema_files()
    print("Exported Power BI Star Schema files:", {k: str(v) for k, v in paths.items()})
