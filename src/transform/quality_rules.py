"""Stage 2 (Steps 4–7): Deduplication, imputation, IQR/Z-score outlier tagging, and feature engineering."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Tuple

import numpy as np
import pandas as pd
from sqlalchemy.engine import Engine

from src.config import DATA_PROCESSED_DIR, OFFICIAL_14_KHANS, create_db_engine, get_batch_dir
from src.transform.clean_merge import align_web_listings

logger = logging.getLogger(__name__)


def safe_write_csv(df: pd.DataFrame, path: Path) -> Path:
    """Atomically write DataFrame to CSV; if locked (e.g. open in Excel), fall back cleanly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=path.parent,
            prefix=f".{path.stem}_",
            suffix=".tmp",
            encoding="utf-8",
            newline="",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            df.to_csv(tmp_file, index=False)

        try:
            os.replace(tmp_path, path)
            tmp_path = None
            return path
        except PermissionError:
            alt_path = path.with_name(f"{path.stem}_latest{path.suffix}")
            logger.warning("Target file %s is locked (open in another program); writing to %s", path, alt_path)
            os.replace(tmp_path, alt_path)
            tmp_path = None
            return alt_path
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def deduplicate_listings(df: pd.DataFrame) -> pd.DataFrame:
    """Step 4: Remove cross-posted duplicates (SQL ROW_NUMBER() window equivalent)."""
    if df.empty:
        return df.copy()

    work = df.copy()
    work = work.sort_values(by=["listing_date"], ascending=[False], na_position="last")
    subset_cols = [
        "district_khan",
        "property_type",
        "monthly_rent_usd",
        "area_sqm",
        "bedrooms",
        "source_type",
    ]
    before = len(work)
    deduped = work.drop_duplicates(subset=subset_cols, keep="first").reset_index(drop=True)
    logger.info(
        "Step 4 Deduplication: removed %d duplicate rows (%d -> %d).",
        before - len(deduped),
        before,
        len(deduped),
    )
    return deduped


def apply_missing_value_rules(df: pd.DataFrame) -> pd.DataFrame:
    """Step 5: Apply <5% critical-field deletion + Group Median (numeric) & Mode (categorical) imputation."""
    if df.empty:
        return df.copy()

    work = df.copy()
    total = len(work)
    missing_khan_ratio = work["district_khan"].isna().mean()
    if missing_khan_ratio > 0:
        if missing_khan_ratio < 0.05:
            logger.info("Rule 1 (<5%% missing): Dropping %.2f%% rows with missing district_khan.", missing_khan_ratio * 100)
        else:
            logger.warning(
                "Missing district_khan ratio is %.2f%% (>=5%%); dropping unmapped rows to preserve warehouse FK integrity.",
                missing_khan_ratio * 100,
            )
        work = work.dropna(subset=["district_khan"]).reset_index(drop=True)

    # Group Median imputation for skewed numeric features (monthly_rent_usd, area_sqm)
    for col in ["monthly_rent_usd", "area_sqm"]:
        group_median = work.groupby(["district_khan", "property_type"])[col].transform("median")
        prop_median = work.groupby("property_type")[col].transform("median")
        global_median = work[col].median()
        work[col] = work[col].fillna(group_median).fillna(prop_median).fillna(global_median)
        work[col] = work[col].round(2)

    # Group Mode imputation for categorical furnishing_status
    def _safe_mode(series: pd.Series) -> str:
        modes = series.dropna().mode()
        return str(modes.iloc[0]) if not modes.empty else "Semi-Furnished"

    prop_modes = work.groupby("property_type")["furnishing_status"].transform(_safe_mode)
    overall_mode = _safe_mode(work["furnishing_status"])
    work["furnishing_status"] = work["furnishing_status"].fillna(prop_modes).fillna(overall_mode)

    default_beds = np.where(work["property_type"].isin(["Student Room", "Studio/Apartment"]), 1, 2)
    work["bedrooms"] = work["bedrooms"].fillna(pd.Series(default_beds, index=work.index)).astype(int)

    logger.info("Step 5 Missing Value Handling complete (%d -> %d rows).", total, len(work))
    return work


def enforce_domain_bounds(df: pd.DataFrame) -> pd.DataFrame:
    """Filter out impossible typo rows outside warehouse validity bounds before loading."""
    if df.empty:
        return df.copy()

    before = len(df)
    valid_mask = (
        df["monthly_rent_usd"].between(30.0, 10000.0)
        & df["area_sqm"].between(10.0, 1500.0)
        & (df["bedrooms"] >= 0)
    )
    filtered = df.loc[valid_mask].reset_index(drop=True)
    dropped = before - len(filtered)
    if dropped > 0:
        logger.info("Filtered %d out-of-domain typo rows outside validity bounds.", dropped)
    return filtered


def detect_outliers_and_cap(df: pd.DataFrame) -> pd.DataFrame:
    """Step 6: Non-destructive outlier detection (1.5x IQR + Z-score |Z|>3) and 95th-percentile capping."""
    if df.empty:
        return df.copy()

    work = df.copy()
    rent = work["monthly_rent_usd"].astype(float)

    q1 = float(rent.quantile(0.25))
    q3 = float(rent.quantile(0.75))
    iqr = q3 - q1
    lower_bound = q1 - 1.5 * iqr
    upper_bound = q3 + 1.5 * iqr

    mean_rent = float(rent.mean())
    std_rent = float(rent.std(ddof=0))
    if std_rent > 0:
        z_scores = (rent - mean_rent) / std_rent
    else:
        z_scores = pd.Series(0.0, index=work.index)

    p95 = float(rent.quantile(0.95))

    work["z_score"] = z_scores.round(4)
    work["is_outlier"] = (rent < lower_bound) | (rent > upper_bound) | (z_scores.abs() > 3.0)
    work["monthly_rent_capped"] = np.minimum(rent, p95).round(2)

    logger.info(
        "Step 6 Outlier Detection: Q1=%.2f, Q3=%.2f, IQR=%.2f, Bounds=[%.2f, %.2f], Flagged=%d, P95 Cap=%.2f",
        q1,
        q3,
        iqr,
        lower_bound,
        upper_bound,
        int(work["is_outlier"].sum()),
        p95,
    )
    return work


def _compute_listing_hash(row: pd.Series) -> str:
    """Deterministic SHA-256 natural business key for idempotent Star Schema upserts."""
    key = "|".join(
        [
            str(row["district_khan"]),
            str(row["property_type"]),
            f"{float(row['monthly_rent_usd']):.2f}",
            f"{float(row['area_sqm']):.2f}",
            str(int(row["bedrooms"])),
            str(row["source_type"]),
        ]
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Step 7: Compute price_per_sqm, affordability_tier, spatial metadata, amenity flags, and listing_hash."""
    if df.empty:
        return df.copy()

    work = df.copy()
    work["price_per_sqm"] = (work["monthly_rent_usd"] / work["area_sqm"]).round(2)

    conditions = [
        work["monthly_rent_usd"] < 300.0,
        work["monthly_rent_usd"] <= 800.0,
    ]
    work["affordability_tier"] = np.select(conditions, ["Budget", "Mid-Range"], default="Luxury")

    amen = work["amenities_text"].fillna("").astype(str).str.lower()
    work["has_wifi"] = amen.str.contains(r"wi[\s\-]?fi|internet", regex=True)
    work["has_aircon"] = amen.str.contains(r"air[\s\-]*con(?:dition\w*)?|a/c|\bac\b", regex=True)
    work["has_parking"] = amen.str.contains(r"park|garage|moto", regex=True)
    work["has_security"] = amen.str.contains(r"security|guard|cctv|24/7", regex=True)

    # Enrich flat output with official Khan spatial & benchmark attributes
    work["urban_zone"] = work["district_khan"].map(lambda k: OFFICIAL_14_KHANS[k]["urban_zone"])
    work["distance_to_cadt_km"] = work["district_khan"].map(lambda k: OFFICIAL_14_KHANS[k]["distance_to_cadt_km"])
    work["latitude"] = work["district_khan"].map(lambda k: OFFICIAL_14_KHANS[k]["latitude"])
    work["longitude"] = work["district_khan"].map(lambda k: OFFICIAL_14_KHANS[k]["longitude"])
    work["benchmark_median_usd"] = work["district_khan"].map(lambda k: OFFICIAL_14_KHANS[k]["benchmark_median_usd"])

    if "listing_title" not in work.columns:
        work["listing_title"] = "Phnom Penh Rental Listing"
    if "image_url" not in work.columns:
        work["image_url"] = ""

    work["listing_hash"] = work.apply(_compute_listing_hash, axis=1)
    work = work.sort_values(by=["listing_date"], ascending=False).drop_duplicates(
        subset=["listing_hash"], keep="first"
    ).reset_index(drop=True)
    return work


def apply_all_quality_rules(df: pd.DataFrame) -> pd.DataFrame:
    """Execute Steps 4–7 sequentially on an aligned DataFrame."""
    df = apply_missing_value_rules(df)
    df = enforce_domain_bounds(df)
    df = deduplicate_listings(df)
    df = detect_outliers_and_cap(df)
    df = engineer_features(df)
    return df


def run_transform_pipeline(
    batch_date: str | None = None,
    use_db: bool = True,
    engine: Engine | None = None,
) -> Tuple[pd.DataFrame, Path]:
    """Read staged secondary web listings (PostgreSQL or raw CSV), run Steps 1–7, and save cleaned CSV."""
    run_date = batch_date or date.today().isoformat()
    if use_db:
        owns_engine = engine is None
        db_engine = engine or create_db_engine(role="etl")
        try:
            df_web = pd.read_sql("SELECT * FROM staging.stg_web_listings;", db_engine)
        finally:
            if owns_engine:
                db_engine.dispose()
    else:
        raw_dir = get_batch_dir(run_date)
        df_web = pd.read_csv(raw_dir / "web_listings.csv", dtype=str)

    aligned = align_web_listings(df_web, fallback_date=run_date)
    cleaned = apply_all_quality_rules(aligned)

    proc_dir = get_batch_dir(run_date, base_dir=DATA_PROCESSED_DIR)
    dated_path = safe_write_csv(cleaned, proc_dir / "clean_rental_listings.csv")
    latest_path = safe_write_csv(cleaned, DATA_PROCESSED_DIR / "clean_rental_listings_latest.csv")
    logger.info(
        "Saved cleaned warehouse-ready dataset -> %s & %s (%d rows)",
        dated_path,
        latest_path,
        len(cleaned),
    )
    return cleaned, dated_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    df_out, path_out = run_transform_pipeline(use_db=False)
    print(f"Transformed {len(df_out)} rows -> {path_out}")
