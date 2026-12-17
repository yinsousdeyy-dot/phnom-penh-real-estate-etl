"""Modular Statistical Data Analysis (SDA) Test Runner for Phnom Penh Real Estate.

Designed for the CADT Statistical Data Analysis course and built to adapt cleanly
as ingested data grows (more rows, all 14 Khans, new property types, Phase-2
Primary Student Survey responses, and multi-date historical snapshots).

Code Sections:
  SECTION 1 : Data Loading & Growth Readiness Audit
  SECTION 2 : Univariate Descriptive Summary & Outlier Sensitivity
  SECTION 3 : H1 - Normality & Log-Normal Transformation Suite
  SECTION 4 : H2 - Two-Sample Independent Group Tests (Zones, Portals, Survey)
  SECTION 5 : H3 - Multi-Group Comparison (ANOVA, Kruskal-Wallis & Post-Hoc)
  SECTION 6 : H4 - Categorical Association (Chi-Square, Cochran Fallback, GoF)
  SECTION 7 : H5 - Correlation, Simple OLS & Multiple Log-Regression + Diagnostics
  SECTION 8 : Benchmark & Auto-Unlocked Growth Tests (Binomial, Paired, Time/Survey)
  SECTION 9 : Master Hypothesis Table, Report Exporter & CLI Entrypoint

Usage:
  python -m src.analysis.run_sda_tests
  python -m src.analysis.run_sda_tests --pricing-view no_outliers --alpha 0.05 --export
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import math
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.stats_analysis import (
    INNER_CITY_KHANS,
    check_normality_and_log_transform,
    compute_univariate_summary,
    run_anova_property_types,
    run_chisquare_independence,
    run_ols_regression,
    run_welch_ttest_zones,
)
from src.config import DATA_POWERBI_DIR, DATA_PROCESSED_DIR, create_db_engine

logger = logging.getLogger(__name__)

AMENITY_FLAG_COLS = ["has_wifi", "has_aircon", "has_parking", "has_security"]
MIN_AMENITY_CELL = 5
MIN_KHAN_BENCHMARK_N = 5


# ============================================================================
# SECTION 1: Data Loading & Growth Readiness Audit
# ============================================================================
def _load_star_schema_from_postgres() -> Tuple[pd.DataFrame, str] | None:
    """Load full joined listing data (Secondary + Primary) from PostgreSQL mart.* via viz_reader."""
    if not os.getenv("POSTGRES_HOST"):
        return None
    engine = None
    try:
        from sqlalchemy import text

        engine = create_db_engine(role="viz", connect_timeout=2)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1;"))
            df = pd.read_sql("SELECT * FROM mart.vw_rental_listings;", conn)
            if not df.empty:
                return df, "PostgreSQL Warehouse (mart.*)"
    except Exception as exc:
        logger.debug("PostgreSQL unavailable for SDA loader (%s); falling back to Power BI CSVs.", exc)
    finally:
        if engine is not None:
            engine.dispose()
    return None


def _load_star_schema_from_csv(csv_dir: Path = DATA_POWERBI_DIR) -> Tuple[pd.DataFrame, str]:
    """Load and join relational Star Schema CSV tables from `data/powerbi/`."""
    required = [
        "fact_rental_listings.csv",
        "dim_location.csv",
        "dim_property_type.csv",
        "dim_date.csv",
        "dim_source.csv",
    ]
    missing = [name for name in required if not (csv_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing Star Schema CSV files in {csv_dir}: {missing}")

    fact = pd.read_csv(csv_dir / "fact_rental_listings.csv")
    dim_loc = pd.read_csv(csv_dir / "dim_location.csv")
    dim_prop = pd.read_csv(csv_dir / "dim_property_type.csv")
    dim_date = pd.read_csv(csv_dir / "dim_date.csv")
    dim_src = pd.read_csv(csv_dir / "dim_source.csv")

    joined = (
        fact.merge(dim_loc, on="location_key", how="left")
        .merge(dim_prop, on="property_type_key", how="left")
        .merge(dim_date, on="date_key", how="left")
        .merge(dim_src, on="source_key", how="left")
        .rename(columns={"property_category": "property_type", "full_date": "listing_date"})
    )
    return joined, f"Power BI Star Schema CSV ({csv_dir})"


def prepare_active_rent(df: pd.DataFrame, pricing_view: str = "all") -> pd.DataFrame:
    """Attach `active_rent_usd` column according to the requested pricing view."""
    view = pricing_view.strip().lower()
    work = df.copy()
    if "is_outlier" in work.columns:
        work["is_outlier"] = work["is_outlier"].astype(bool)
    else:
        work["is_outlier"] = False

    if view == "no_outliers":
        work = work.loc[~work["is_outlier"]].reset_index(drop=True)
        work["active_rent_usd"] = pd.to_numeric(work["monthly_rent_usd"], errors="coerce")
    elif view == "capped":
        col = "monthly_rent_capped" if "monthly_rent_capped" in work.columns else "monthly_rent_usd"
        work["active_rent_usd"] = pd.to_numeric(work[col], errors="coerce")
    else:
        work["active_rent_usd"] = pd.to_numeric(work["monthly_rent_usd"], errors="coerce")
    return work


def load_sda_dataset(
    source: str = "auto",
    pricing_view: str = "all",
    csv_dir: Path = DATA_POWERBI_DIR,
) -> Tuple[pd.DataFrame, str]:
    """Load the latest rental market Star Schema dataset for SDA execution."""
    mode = source.strip().lower()
    if mode == "postgres":
        pg = _load_star_schema_from_postgres()
        if pg is None:
            raise RuntimeError("PostgreSQL source requested but database is not reachable.")
        raw_df, backend = pg
    elif mode == "powerbi":
        raw_df, backend = _load_star_schema_from_csv(csv_dir=csv_dir)
    else:
        pg = _load_star_schema_from_postgres()
        raw_df, backend = pg if pg is not None else _load_star_schema_from_csv(csv_dir=csv_dir)

    return prepare_active_rent(raw_df, pricing_view=pricing_view), backend


def audit_variable_readiness(df: pd.DataFrame) -> Dict[str, Any]:
    """Inspect dataset shape and dynamically detect which SDA tests can activate."""
    n_rows = int(len(df))
    source_counts = df["source_type"].value_counts().to_dict() if "source_type" in df.columns else {}
    portal_counts = df["source_name"].value_counts().to_dict() if "source_name" in df.columns else {}
    prop_counts = df["property_type"].value_counts().to_dict() if "property_type" in df.columns else {}
    unique_dates = (
        sorted(df["listing_date"].dropna().astype(str).unique().tolist())
        if "listing_date" in df.columns
        else []
    )

    testable_amenities: List[str] = []
    skipped_amenities: Dict[str, str] = {}
    for col in AMENITY_FLAG_COLS:
        if col not in df.columns:
            skipped_amenities[col] = "column_missing"
            continue
        bools = df[col].fillna(False).astype(bool)
        n_true = int(bools.sum())
        n_false = int((~bools).sum())
        if n_true >= MIN_AMENITY_CELL and n_false >= MIN_AMENITY_CELL:
            testable_amenities.append(col)
        else:
            skipped_amenities[col] = f"low_variance (True={n_true}, False={n_false})"

    survey_n = int(source_counts.get("Primary Survey", 0))
    return {
        "n_rows": n_rows,
        "n_khans": int(df["district_khan"].nunique()) if "district_khan" in df.columns else 0,
        "n_property_types": int(df["property_type"].nunique()) if "property_type" in df.columns else 0,
        "property_counts": prop_counts,
        "portal_counts": portal_counts,
        "source_counts": source_counts,
        "outlier_count": int(df["is_outlier"].sum()) if "is_outlier" in df.columns else 0,
        "unique_dates": unique_dates,
        "n_dates": len(unique_dates),
        "multi_date_ready": len(unique_dates) >= 2,
        "survey_ready": survey_n >= 5,
        "testable_amenities": testable_amenities,
        "skipped_amenities": skipped_amenities,
    }


# ============================================================================
# SECTION 2: Univariate Descriptive Summary & Outlier Sensitivity
# ============================================================================
def compute_mad_outliers(series: pd.Series, threshold: float = 3.5) -> Dict[str, Any]:
    """Detect outliers via Modified Z-Score (Median Absolute Deviation; Iglewicz & Hoaglin)."""
    clean = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    if clean.empty:
        return {"mad": 0.0, "mad_outlier_count": 0, "mad_outlier_pct": 0.0}

    med = float(clean.median())
    mad = float(np.median(np.abs(clean - med)))
    if mad <= 0.0:
        return {"mad": 0.0, "mad_outlier_count": 0, "mad_outlier_pct": 0.0}

    mod_z = 0.6745 * (clean - med) / mad
    flagged = int((np.abs(mod_z) > threshold).sum())
    return {
        "mad": round(mad, 2),
        "threshold": threshold,
        "mad_outlier_count": flagged,
        "mad_outlier_pct": round(flagged / len(clean) * 100.0, 2),
    }


def run_univariate_and_outlier_audit(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute univariate stats, MAD outlier check, and 3-view sensitivity comparison."""
    active_summary = compute_univariate_summary(df["active_rent_usd"])
    mad_info = compute_mad_outliers(df["active_rent_usd"])

    sensitivity: Dict[str, Dict[str, Any]] = {}
    for view_name in ("all", "capped", "no_outliers"):
        sub = prepare_active_rent(df, pricing_view=view_name)
        u = compute_univariate_summary(sub["active_rent_usd"])
        if u:
            sensitivity[view_name] = {
                "n": u["n"],
                "mean": u["mean"],
                "std": u["std"],
                "ci_95": [u["ci_95_low"], u["ci_95_high"]],
                "median": u["median"],
                "iqr": u["iqr"],
                "skewness": u["skewness"],
            }

    return {
        "active_summary": active_summary,
        "mad_outliers": mad_info,
        "sensitivity": sensitivity,
    }


# ============================================================================
# SECTION 3: H1 - Normality & Log-Normal Transformation Suite
# ============================================================================
def _anderson_summary(values: np.ndarray, alpha: float = 0.05) -> Dict[str, Any]:
    try:
        res = stats.anderson(values, dist="norm", method="interpolate")
        stat_val = float(res.statistic)
        p_val = float(res.pvalue)
        return {
            "statistic": round(stat_val, 4),
            "p_value": p_val,
            "reject_normal_at_05": bool(p_val < alpha),
        }
    except TypeError:
        res = stats.anderson(values, dist="norm")
        crit_5 = None
        for sl, cv in zip(res.significance_level, res.critical_values):
            if abs(float(sl) - 5.0) < 1e-6:
                crit_5 = float(cv)
                break
        stat_val = float(res.statistic)
        return {
            "statistic": round(stat_val, 4),
            "critical_5pct": round(crit_5, 4) if crit_5 is not None else None,
            "reject_normal_at_05": bool(crit_5 is not None and stat_val > crit_5),
        }


def run_normality_suite(series: pd.Series, alpha: float = 0.05) -> Dict[str, Any]:
    """H1: Run Shapiro-Wilk, D'Agostino-Pearson K2, and Anderson-Darling on raw vs. ln(rent)."""
    clean = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    clean = clean[clean > 0]
    if len(clean) < 3:
        return {"valid": False, "reason": "Need at least 3 positive observations."}

    base_metrics, _, _ = check_normality_and_log_transform(clean)
    raw_vals = clean.values
    log_vals = np.log(raw_vals)

    dagostino_raw: Dict[str, Any] = {"valid": False}
    dagostino_log: Dict[str, Any] = {"valid": False}
    if len(raw_vals) >= 8:
        k2_r, p_k2_r = stats.normaltest(raw_vals)
        k2_l, p_k2_l = stats.normaltest(log_vals)
        dagostino_raw = {"valid": True, "k2": round(float(k2_r), 4), "p_value": float(p_k2_r)}
        dagostino_log = {"valid": True, "k2": round(float(k2_l), 4), "p_value": float(p_k2_l)}

    ad_raw = _anderson_summary(raw_vals)
    ad_log = _anderson_summary(log_vals)

    raw_non_normal = bool(base_metrics["raw_shapiro_p"] < alpha)
    log_improves = bool(
        abs(float(base_metrics["log_skew"])) < abs(float(base_metrics["raw_skew"]))
        and float(base_metrics["log_shapiro_w"]) > float(base_metrics["raw_shapiro_w"])
    )
    recommendation = (
        "Raw rent is strongly non-normal (right-skewed); use Median/IQR, Mann-Whitney/Kruskal-Wallis, "
        "and ln(rent) for parametric tests."
        if raw_non_normal
        else "Raw rent does not significantly deviate from normality; parametric tests are safe."
    )

    return {
        "valid": True,
        **base_metrics,
        "dagostino_raw": dagostino_raw,
        "dagostino_log": dagostino_log,
        "anderson_raw": ad_raw,
        "anderson_log": ad_log,
        "raw_non_normal": raw_non_normal,
        "log_improves_normality": log_improves,
        "recommendation": recommendation,
    }


# ============================================================================
# SECTION 4: H2 - Two-Sample Independent Group Tests
# ============================================================================
def _two_sample_comparison(
    group_a: pd.Series,
    group_b: pd.Series,
    label_a: str,
    label_b: str,
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Run Levene, Brown-Forsythe, Welch's t-Test, Mann-Whitney U, Cohen's d & Rank-Biserial r."""
    a = pd.to_numeric(group_a, errors="coerce").dropna().astype(float)
    b = pd.to_numeric(group_b, errors="coerce").dropna().astype(float)
    if len(a) < 2 or len(b) < 2:
        return {
            "valid": False,
            "reason": f"Need >=2 rows per group ({label_a}={len(a)}, {label_b}={len(b)}).",
        }

    lev_stat, lev_p = stats.levene(a, b, center="mean")
    bf_stat, bf_p = stats.levene(a, b, center="median")
    t_stat, p_welch = stats.ttest_ind(a, b, equal_var=False)
    u_stat, p_mann = stats.mannwhitneyu(a, b, alternative="two-sided")

    # Cohen's d (pooled SD)
    n1, n2 = len(a), len(b)
    var1, var2 = float(a.var(ddof=1)), float(b.var(ddof=1))
    pooled_sd = math.sqrt(((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2)) if (n1 + n2) > 2 else 0.0
    cohens_d = (float(a.mean()) - float(b.mean())) / pooled_sd if pooled_sd > 0 else 0.0

    # Rank-Biserial correlation from Mann-Whitney U
    rank_biserial_r = (2.0 * float(u_stat)) / (n1 * n2) - 1.0

    return {
        "valid": True,
        "label_a": label_a,
        "label_b": label_b,
        "n_a": int(n1),
        "n_b": int(n2),
        "mean_a": round(float(a.mean()), 2),
        "median_a": round(float(a.median()), 2),
        "mean_b": round(float(b.mean()), 2),
        "median_b": round(float(b.median()), 2),
        "levene_stat": round(float(lev_stat), 4),
        "levene_p": float(lev_p),
        "brown_forsythe_stat": round(float(bf_stat), 4),
        "brown_forsythe_p": float(bf_p),
        "equal_variance_assumed": bool(bf_p >= alpha),
        "welch_t": round(float(t_stat), 4),
        "welch_p": float(p_welch),
        "mann_whitney_u": round(float(u_stat), 2),
        "mann_whitney_p": float(p_mann),
        "cohens_d": round(float(cohens_d), 4),
        "rank_biserial_r": round(float(rank_biserial_r), 4),
        "significant_welch": bool(p_welch < alpha),
        "significant_mann_whitney": bool(p_mann < alpha),
    }


def run_zone_two_sample_suite(df: pd.DataFrame, alpha: float = 0.05) -> Dict[str, Any]:
    """H2: Compare Inner City vs. Outer/Campus Khans (+ outlier sensitivity, Portals, Survey)."""
    work = df.dropna(subset=["district_khan", "active_rent_usd"]).copy()
    inner_mask = work["district_khan"].isin(INNER_CITY_KHANS)

    primary = _two_sample_comparison(
        work.loc[inner_mask, "active_rent_usd"],
        work.loc[~inner_mask, "active_rent_usd"],
        label_a="Inner City",
        label_b="Outer/Campus Khans",
        alpha=alpha,
    )
    # Cross-check compatibility with existing dashboard helper
    base_welch = run_welch_ttest_zones(work, rent_col="active_rent_usd")

    # Sensitivity check excluding flagged luxury outliers
    no_out = work.loc[~work["is_outlier"]].copy()
    no_out_mask = no_out["district_khan"].isin(INNER_CITY_KHANS)
    sensitivity_no_outliers = _two_sample_comparison(
        no_out.loc[no_out_mask, "active_rent_usd"],
        no_out.loc[~no_out_mask, "active_rent_usd"],
        label_a="Inner City (no outliers)",
        label_b="Outer/Campus (no outliers)",
        alpha=alpha,
    )

    # Secondary comparison: top 2 web portals (adapts automatically if more portals arrive)
    portal_comparison: Dict[str, Any] = {"valid": False, "reason": "Fewer than 2 active portals."}
    if "source_name" in work.columns:
        portal_counts = work["source_name"].value_counts()
        eligible_portals = portal_counts[portal_counts >= 2].index.tolist()
        if len(eligible_portals) >= 2:
            p1, p2 = eligible_portals[0], eligible_portals[1]
            portal_comparison = _two_sample_comparison(
                work.loc[work["source_name"] == p1, "active_rent_usd"],
                work.loc[work["source_name"] == p2, "active_rent_usd"],
                label_a=str(p1),
                label_b=str(p2),
                alpha=alpha,
            )

    # Auto-unlocked Phase-2 test: Secondary Web Scrape vs. Primary Survey
    survey_comparison: Dict[str, Any] = {
        "valid": False,
        "reason": "Phase-2 Primary Survey not yet present in dataset.",
    }
    if "source_type" in work.columns:
        web_vals = work.loc[work["source_type"] == "Secondary Web Scrape", "active_rent_usd"]
        srv_vals = work.loc[work["source_type"] == "Primary Survey", "active_rent_usd"]
        if len(web_vals) >= 2 and len(srv_vals) >= 2:
            survey_comparison = _two_sample_comparison(
                web_vals,
                srv_vals,
                label_a="Secondary Web Scrape",
                label_b="Primary Survey",
                alpha=alpha,
            )

    return {
        "inner_vs_outer": primary,
        "base_welch_check": base_welch,
        "sensitivity_no_outliers": sensitivity_no_outliers,
        "portal_comparison": portal_comparison,
        "web_vs_survey": survey_comparison,
    }


# ============================================================================
# SECTION 5: H3 - Multi-Group Comparison (ANOVA, Kruskal-Wallis & Post-Hoc)
# ============================================================================
def _eta_squared(groups: List[np.ndarray]) -> float:
    all_vals = np.concatenate(groups)
    grand_mean = float(np.mean(all_vals))
    ss_total = float(np.sum((all_vals - grand_mean) ** 2))
    if ss_total <= 0.0:
        return 0.0
    ss_between = sum(len(g) * (float(np.mean(g)) - grand_mean) ** 2 for g in groups)
    return ss_between / ss_total


def run_multigroup_anova_suite(
    df: pd.DataFrame,
    group_col: str = "property_type",
    rent_col: str = "active_rent_usd",
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """H3: One-Way ANOVA (raw & ln), Kruskal-Wallis, Levene, effect sizes & Post-Hoc tests."""
    work = df.dropna(subset=[group_col, rent_col]).copy()
    names: List[str] = []
    groups: List[np.ndarray] = []
    log_groups: List[np.ndarray] = []

    for label, grp in work.groupby(group_col):
        vals = pd.to_numeric(grp[rent_col], errors="coerce").dropna().astype(float)
        vals = vals[vals > 0]
        if len(vals) >= 2:
            names.append(str(label))
            groups.append(vals.values)
            log_groups.append(np.log(vals.values))

    if len(groups) < 2:
        return {"valid": False, "reason": f"Need at least 2 `{group_col}` groups with >=2 rows."}

    if group_col == "property_type":
        base = run_anova_property_types(work, rent_col=rent_col)
        group_summary = base["group_summary"].to_dict("records")
        f_raw, p_raw = base["f_stat_raw"], base["p_value_raw"]
        f_log, p_log = base["f_stat_log"], base["p_value_log"]
        h_stat, p_kw = base["kruskal_h"], base["kruskal_p"]
    else:
        f_raw, p_raw = stats.f_oneway(*groups)
        f_log, p_log = stats.f_oneway(*log_groups)
        h_stat, p_kw = stats.kruskal(*groups)
        f_raw, p_raw = round(float(f_raw), 4), float(p_raw)
        f_log, p_log = round(float(f_log), 4), float(p_log)
        h_stat, p_kw = round(float(h_stat), 4), float(p_kw)
        group_summary = [
            {
                group_col: nm,
                "n": int(len(arr)),
                "mean_usd": round(float(np.mean(arr)), 2),
                "median_usd": round(float(np.median(arr)), 2),
                "sd_usd": round(float(np.std(arr, ddof=1)), 2),
            }
            for nm, arr in zip(names, groups)
        ]

    lev_raw_s, lev_raw_p = stats.levene(*groups, center="median")
    lev_log_s, lev_log_p = stats.levene(*log_groups, center="median")

    n_total = sum(len(g) for g in groups)
    k = len(groups)
    eta2_raw = _eta_squared(groups)
    eta2_log = _eta_squared(log_groups)
    eps2_kw = max(0.0, (float(h_stat) - k + 1) / (n_total - k)) if n_total > k else 0.0

    # Post-hoc pairwise tests (triggered when omnibus test is significant)
    posthoc_tukey_log: List[Dict[str, Any]] = []
    posthoc_mann_bonf: List[Dict[str, Any]] = []
    if p_log < alpha or p_kw < alpha:
        tukey = stats.tukey_hsd(*log_groups)
        n_pairs = k * (k - 1) // 2
        for i, j in itertools.combinations(range(k), 2):
            p_tukey = float(tukey.pvalue[i, j])
            diff_log = float(tukey.statistic[i, j])
            posthoc_tukey_log.append(
                {
                    "pair": f"{names[i]} vs. {names[j]}",
                    "log_mean_diff": round(diff_log, 4),
                    "p_adj": p_tukey,
                    "significant": bool(p_tukey < alpha),
                }
            )
            _, p_mw_raw = stats.mannwhitneyu(groups[i], groups[j], alternative="two-sided")
            p_mw_adj = min(1.0, float(p_mw_raw) * n_pairs)
            posthoc_mann_bonf.append(
                {
                    "pair": f"{names[i]} vs. {names[j]}",
                    "median_diff_usd": round(float(np.median(groups[i]) - np.median(groups[j])), 2),
                    "p_bonferroni": p_mw_adj,
                    "significant": bool(p_mw_adj < alpha),
                }
            )

    return {
        "valid": True,
        "group_col": group_col,
        "n_groups": k,
        "n_total": n_total,
        "levene_raw_stat": round(float(lev_raw_s), 4),
        "levene_raw_p": float(lev_raw_p),
        "levene_log_stat": round(float(lev_log_s), 4),
        "levene_log_p": float(lev_log_p),
        "f_stat_raw": f_raw,
        "p_value_raw": p_raw,
        "f_stat_log": f_log,
        "p_value_log": p_log,
        "eta_squared_raw": round(eta2_raw, 4),
        "eta_squared_log": round(eta2_log, 4),
        "kruskal_h": h_stat,
        "kruskal_p": p_kw,
        "epsilon_squared_kw": round(eps2_kw, 4),
        "group_summary": group_summary,
        "posthoc_tukey_log": posthoc_tukey_log,
        "posthoc_mann_bonferroni": posthoc_mann_bonf,
    }


# ============================================================================
# SECTION 6: H4 - Categorical Association & Goodness-of-Fit Suite
# ============================================================================
def _extract_top_residuals(crosstab: pd.DataFrame, expected: pd.DataFrame, threshold: float = 2.0) -> List[Dict[str, Any]]:
    std_res = (crosstab - expected) / np.sqrt(expected.replace(0, np.nan))
    drivers: List[Dict[str, Any]] = []
    for row_lbl in std_res.index:
        for col_lbl in std_res.columns:
            val = float(std_res.loc[row_lbl, col_lbl])
            if not math.isnan(val) and abs(val) >= threshold:
                drivers.append(
                    {
                        "row": str(row_lbl),
                        "col": str(col_lbl),
                        "observed": int(crosstab.loc[row_lbl, col_lbl]),
                        "expected": round(float(expected.loc[row_lbl, col_lbl]), 2),
                        "std_residual": round(val, 2),
                        "direction": "higher than expected" if val > 0 else "lower than expected",
                    }
                )
    return sorted(drivers, key=lambda d: abs(d["std_residual"]), reverse=True)


def run_categorical_association_suite(df: pd.DataFrame, alpha: float = 0.05) -> Dict[str, Any]:
    """H4: Chi-Square (urban_zone x affordability_tier), Cochran fallback, residuals & GoF."""
    primary = run_chisquare_independence(df, row_col="urban_zone", col_col="affordability_tier")
    result: Dict[str, Any] = {"valid": bool(primary.get("valid", False))}

    if primary.get("valid"):
        drivers = _extract_top_residuals(primary["crosstab"], primary["expected"])
        result["primary"] = {
            "chi2": primary["chi2"],
            "dof": primary["dof"],
            "p_value": primary["p_value"],
            "cramers_v": primary["cramers_v"],
            "min_expected": primary["min_expected"],
            "pct_expected_below_5": primary["pct_expected_below_5"],
            "cochran_assumption_met": primary["cochran_assumption_met"],
            "significant": bool(primary["p_value"] < alpha),
            "top_residual_drivers": drivers,
        }

        # Automatic Cochran fallback: collapse sparse zones -> Inner City vs. Non-Inner City
        if not primary["cochran_assumption_met"] and "district_khan" in df.columns:
            work = df.copy()
            work["zone_collapsed"] = np.where(
                work["district_khan"].isin(INNER_CITY_KHANS), "Inner City", "Non-Inner City"
            )
            collapsed = run_chisquare_independence(work, row_col="zone_collapsed", col_col="affordability_tier")
            if collapsed.get("valid"):
                result["cochran_fallback_2x3"] = {
                    "chi2": collapsed["chi2"],
                    "dof": collapsed["dof"],
                    "p_value": collapsed["p_value"],
                    "cramers_v": collapsed["cramers_v"],
                    "min_expected": collapsed["min_expected"],
                    "pct_expected_below_5": collapsed["pct_expected_below_5"],
                    "cochran_assumption_met": collapsed["cochran_assumption_met"],
                    "significant": bool(collapsed["p_value"] < alpha),
                    "top_residual_drivers": _extract_top_residuals(collapsed["crosstab"], collapsed["expected"]),
                }

    # Chi-Square Goodness-of-Fit: is rental supply evenly spread across active Khans?
    gof: Dict[str, Any] = {"valid": False}
    if "district_khan" in df.columns and df["district_khan"].nunique() >= 2:
        counts = df["district_khan"].value_counts()
        gof_stat, gof_p = stats.chisquare(counts.values)
        gof = {
            "valid": True,
            "n_khans": int(len(counts)),
            "chi2": round(float(gof_stat), 4),
            "dof": int(len(counts) - 1),
            "p_value": float(gof_p),
            "significant_uneven_supply": bool(gof_p < alpha),
            "top_khan": str(counts.index[0]),
            "top_khan_count": int(counts.iloc[0]),
            "bottom_khan": str(counts.index[-1]),
            "bottom_khan_count": int(counts.iloc[-1]),
        }
    result["khan_supply_goodness_of_fit"] = gof
    return result


# ============================================================================
# SECTION 7: H5 - Correlation, Simple OLS & Multiple Log-Regression + Diagnostics
# ============================================================================
def _fit_multiple_log_regression(
    df: pd.DataFrame,
    rent_col: str = "active_rent_usd",
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Fit ln(rent) ~ area_sqm + bedrooms + distance_to_cadt_km + is_inner_city + property_type."""
    needed = ["area_sqm", "bedrooms", "distance_to_cadt_km", "district_khan", "property_type", rent_col]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        return {"valid": False, "reason": f"Missing regression columns: {missing}"}

    work = df[needed].dropna().copy()
    work[rent_col] = pd.to_numeric(work[rent_col], errors="coerce")
    work = work[work[rent_col] > 0].reset_index(drop=True)
    if len(work) < 15:
        return {"valid": False, "reason": f"Need >=15 complete rows for multiple regression (got {len(work)})."}

    y = np.log(work[rent_col].astype(float).values)

    X_df = pd.DataFrame(index=work.index)
    X_df["area_sqm"] = pd.to_numeric(work["area_sqm"], errors="coerce").astype(float)
    X_df["bedrooms"] = pd.to_numeric(work["bedrooms"], errors="coerce").astype(float)
    X_df["distance_to_cadt_km"] = pd.to_numeric(work["distance_to_cadt_km"], errors="coerce").astype(float)
    X_df["is_inner_city"] = work["district_khan"].isin(INNER_CITY_KHANS).astype(float)

    # One-hot encode property_type dynamically (drop most frequent category as reference baseline)
    prop_counts = work["property_type"].value_counts()
    ref_prop = str(prop_counts.index[0])
    for prop_val in sorted(prop_counts.index.tolist()):
        if str(prop_val) == ref_prop:
            continue
        col_key = f"type_{str(prop_val).lower().replace('/', '_').replace(' ', '_')}"
        X_df[col_key] = (work["property_type"] == prop_val).astype(float)

    # Drop any zero-variance predictors safely
    active_cols = [c for c in X_df.columns if X_df[c].nunique() > 1]
    if not active_cols:
        return {"valid": False, "reason": "No predictors with variance."}
    X_df = X_df[active_cols]

    n = len(y)
    k = len(active_cols)
    if n <= k + 2:
        return {"valid": False, "reason": f"Insufficient degrees of freedom (n={n}, k={k})."}

    X = np.column_stack([np.ones(n), X_df.values])
    col_names = ["intercept"] + active_cols

    beta, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    if rank < X.shape[1]:
        return {"valid": False, "reason": "Design matrix is rank-deficient (perfect collinearity)."}

    y_hat = X @ beta
    resid = y - y_hat
    ss_res = float(np.sum(resid ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - k - 1)

    mse = ss_res / (n - k - 1)
    xtx_inv = np.linalg.pinv(X.T @ X)
    se_beta = np.sqrt(np.maximum(0.0, np.diag(mse * xtx_inv)))
    t_vals = np.divide(beta, se_beta, out=np.zeros_like(beta), where=se_beta > 0)
    p_vals = 2.0 * (1.0 - stats.t.cdf(np.abs(t_vals), df=n - k - 1))

    # Overall F-test
    ss_reg = max(0.0, ss_tot - ss_res)
    ms_reg = ss_reg / k
    f_stat = ms_reg / mse if mse > 0 else 0.0
    f_p = float(1.0 - stats.f.cdf(f_stat, dfn=k, dfd=n - k - 1))

    # VIF per predictor
    vifs: Dict[str, float] = {}
    X_pred = X_df.values
    for idx, cname in enumerate(active_cols):
        if k == 1:
            vifs[cname] = 1.0
            continue
        other = np.delete(X_pred, idx, axis=1)
        other_i = np.column_stack([np.ones(n), other])
        b_aux, _, _, _ = np.linalg.lstsq(other_i, X_pred[:, idx], rcond=None)
        pred_aux = other_i @ b_aux
        ss_res_aux = float(np.sum((X_pred[:, idx] - pred_aux) ** 2))
        ss_tot_aux = float(np.sum((X_pred[:, idx] - np.mean(X_pred[:, idx])) ** 2))
        r2_aux = 1.0 - (ss_res_aux / ss_tot_aux) if ss_tot_aux > 0 else 0.0
        vifs[cname] = round(1.0 / (1.0 - r2_aux), 2) if r2_aux < 0.9999 else 999.0

    # Residual diagnostics: Shapiro-Wilk, Breusch-Pagan, Cook's Distance
    res_sample = resid[:5000] if len(resid) > 5000 else resid
    sw_res_w, sw_res_p = stats.shapiro(res_sample)

    e2 = resid ** 2
    b_bp, _, _, _ = np.linalg.lstsq(X, e2, rcond=None)
    e2_hat = X @ b_bp
    ss_res_bp = float(np.sum((e2 - e2_hat) ** 2))
    ss_tot_bp = float(np.sum((e2 - np.mean(e2)) ** 2))
    r2_bp = 1.0 - (ss_res_bp / ss_tot_bp) if ss_tot_bp > 0 else 0.0
    bp_lm = n * max(0.0, r2_bp)
    bp_p = float(1.0 - stats.chi2.cdf(bp_lm, df=k))

    # Leverage & Cook's distance
    h_diag = np.sum((X @ xtx_inv) * X, axis=1)
    denom = np.maximum(1e-9, (1.0 - h_diag) ** 2)
    cooks_d = (resid ** 2 / ((k + 1) * max(mse, 1e-12))) * (h_diag / denom)
    cooks_threshold = 4.0 / n
    influential_count = int((cooks_d > cooks_threshold).sum())

    coefficients: List[Dict[str, Any]] = []
    for cname, b_val, se_val, t_val, p_val in zip(col_names, beta, se_beta, t_vals, p_vals):
        pct_change = (math.exp(float(b_val)) - 1.0) * 100.0 if cname != "intercept" else None
        coefficients.append(
            {
                "term": cname,
                "beta": round(float(b_val), 5),
                "stderr": round(float(se_val), 5),
                "t_stat": round(float(t_val), 4),
                "p_value": float(p_val),
                "significant": bool(p_val < alpha),
                "approx_pct_effect": round(pct_change, 2) if pct_change is not None else None,
                "vif": vifs.get(cname),
            }
        )

    return {
        "valid": True,
        "n": int(n),
        "k_predictors": int(k),
        "reference_property_type": ref_prop,
        "r_squared": round(r2, 4),
        "adj_r_squared": round(adj_r2, 4),
        "f_stat": round(float(f_stat), 4),
        "f_p_value": f_p,
        "max_vif": round(max(vifs.values()), 2) if vifs else 1.0,
        "diagnostics": {
            "residual_shapiro_w": round(float(sw_res_w), 4),
            "residual_shapiro_p": float(sw_res_p),
            "residuals_normal": bool(sw_res_p >= alpha),
            "breusch_pagan_lm": round(float(bp_lm), 4),
            "breusch_pagan_p": bp_p,
            "homoscedastic": bool(bp_p >= alpha),
            "cooks_d_threshold": round(cooks_threshold, 4),
            "influential_points_count": influential_count,
        },
        "coefficients": coefficients,
    }


def run_correlation_and_regression_suite(
    df: pd.DataFrame,
    rent_col: str = "active_rent_usd",
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """H5: Pairwise Pearson/Spearman/Kendall correlations, Simple OLS & Multiple Log-Regression."""
    predictors = [c for c in ("area_sqm", "bedrooms", "distance_to_cadt_km") if c in df.columns]
    targets = [c for c in (rent_col, "price_per_sqm") if c in df.columns]

    correlations: List[Dict[str, Any]] = []
    for pred in predictors:
        for tgt in targets:
            pair = pd.DataFrame(
                {
                    "x": pd.to_numeric(df[pred], errors="coerce"),
                    "y": pd.to_numeric(df[tgt], errors="coerce"),
                }
            ).dropna()
            if len(pair) < 3 or pair["x"].nunique() < 2 or pair["y"].nunique() < 2:
                continue
            r_p, p_p = stats.pearsonr(pair["x"], pair["y"])
            rho_s, p_s = stats.spearmanr(pair["x"], pair["y"])
            tau_k, p_k = stats.kendalltau(pair["x"], pair["y"])
            correlations.append(
                {
                    "predictor": pred,
                    "target": tgt,
                    "n": int(len(pair)),
                    "pearson_r": round(float(r_p), 4),
                    "pearson_p": float(p_p),
                    "spearman_rho": round(float(rho_s), 4),
                    "spearman_p": float(p_s),
                    "kendall_tau": round(float(tau_k), 4),
                    "kendall_p": float(p_k),
                    "significant_spearman": bool(p_s < alpha),
                }
            )

    simple_ols = run_ols_regression(df["area_sqm"], df[rent_col]) if "area_sqm" in df.columns else {}
    multiple_log_ols = _fit_multiple_log_regression(df, rent_col=rent_col, alpha=alpha)

    return {
        "correlations": correlations,
        "simple_ols_area_to_rent": simple_ols,
        "multiple_log_regression": multiple_log_ols,
    }


# ============================================================================
# SECTION 8: Benchmark & Auto-Unlocked Growth Tests
# ============================================================================
def run_benchmark_and_growth_suite(
    df: pd.DataFrame,
    rent_col: str = "active_rent_usd",
    budget_threshold: float = 300.0,
    target_budget_share: float = 0.30,
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Run One-Sample Binomial, Paired Khan Benchmark Wilcoxon, and auto-unlocked growth tests."""
    # 1. One-Sample Exact Binomial Test on Budget Share (<$300/mo vs. target 30%)
    rents = pd.to_numeric(df["monthly_rent_usd"], errors="coerce").dropna()
    n_total = len(rents)
    k_budget = int((rents < budget_threshold).sum())
    binom_res: Dict[str, Any] = {"valid": False}
    if n_total >= 5:
        bt = stats.binomtest(k_budget, n_total, p=target_budget_share, alternative="two-sided")
        obs_share = k_budget / n_total
        se_p = math.sqrt(target_budget_share * (1.0 - target_budget_share) / n_total)
        z_prop = (obs_share - target_budget_share) / se_p if se_p > 0 else 0.0
        binom_res = {
            "valid": True,
            "budget_count": k_budget,
            "n_total": n_total,
            "observed_share_pct": round(obs_share * 100.0, 2),
            "target_share_pct": round(target_budget_share * 100.0, 2),
            "z_stat": round(z_prop, 4),
            "exact_p_value": float(bt.pvalue),
            "significant": bool(bt.pvalue < alpha),
        }

    # 2. Paired Wilcoxon Signed-Rank Test: Observed Khan Median vs. benchmark_median_usd (n >= 5 Khans)
    paired_benchmark: Dict[str, Any] = {"valid": False, "reason": "Insufficient reliable Khans (n>=5)."}
    if {"district_khan", "benchmark_median_usd", rent_col}.issubset(df.columns):
        khan_agg = (
            df.groupby("district_khan", as_index=False)
            .agg(
                n=(rent_col, "count"),
                obs_median=(rent_col, "median"),
                bench_median=("benchmark_median_usd", "first"),
            )
        )
        rel = khan_agg[khan_agg["n"] >= MIN_KHAN_BENCHMARK_N].copy()
        diffs = (rel["obs_median"] - rel["bench_median"]).values
        non_zero = diffs[diffs != 0]
        if len(non_zero) >= 5:
            w_stat, w_p = stats.wilcoxon(non_zero)
            paired_benchmark = {
                "valid": True,
                "n_khans_tested": int(len(rel)),
                "mean_gap_usd": round(float(np.mean(diffs)), 2),
                "median_gap_usd": round(float(np.median(diffs)), 2),
                "wilcoxon_stat": round(float(w_stat), 4),
                "p_value": float(w_p),
                "significant": bool(w_p < alpha),
            }

    # 3. Auto-Unlocked Amenity Tests (only run for flags with >=5 True and >=5 False)
    amenity_tests: Dict[str, Any] = {}
    for col in AMENITY_FLAG_COLS:
        if col not in df.columns:
            continue
        flags = df[col].fillna(False).astype(bool)
        if int(flags.sum()) >= MIN_AMENITY_CELL and int((~flags).sum()) >= MIN_AMENITY_CELL:
            amenity_tests[col] = _two_sample_comparison(
                df.loc[flags, rent_col],
                df.loc[~flags, rent_col],
                label_a=f"{col}=True",
                label_b=f"{col}=False",
                alpha=alpha,
            )

    # 4. Auto-Unlocked Phase-2 Student Survey Correlations
    survey_corrs: Dict[str, Any] = {}
    for col in ("commute_minutes", "satisfaction_rating"):
        if col not in df.columns:
            continue
        pair = pd.DataFrame(
            {
                "x": pd.to_numeric(df[col], errors="coerce"),
                "y": pd.to_numeric(df[rent_col], errors="coerce"),
            }
        ).dropna()
        if len(pair) >= 5 and pair["x"].nunique() >= 2 and pair["y"].nunique() >= 2:
            rho, p_rho = stats.spearmanr(pair["x"], pair["y"])
            tau, p_tau = stats.kendalltau(pair["x"], pair["y"])
            survey_corrs[col] = {
                "n": int(len(pair)),
                "spearman_rho": round(float(rho), 4),
                "spearman_p": float(p_rho),
                "kendall_tau": round(float(tau), 4),
                "kendall_p": float(p_tau),
                "significant": bool(p_rho < alpha),
            }

    # 5. Auto-Unlocked Multi-Date Drift Test (activates when >=2 listing dates exist)
    date_shift: Dict[str, Any] = {"valid": False, "reason": "Only 1 snapshot date present."}
    if "listing_date" in df.columns:
        date_groups = [
            (str(dt), pd.to_numeric(grp[rent_col], errors="coerce").dropna().astype(float))
            for dt, grp in df.groupby("listing_date")
        ]
        date_groups = [(dt, s) for dt, s in date_groups if len(s) >= 2]
        if len(date_groups) == 2:
            (d1, s1), (d2, s2) = date_groups
            date_shift = {
                "test": "Mann-Whitney U (2 snapshot dates)",
                **_two_sample_comparison(s1, s2, label_a=d1, label_b=d2, alpha=alpha),
            }
        elif len(date_groups) >= 3:
            h_dt, p_dt = stats.kruskal(*[s.values for _, s in date_groups])
            date_shift = {
                "valid": True,
                "test": "Kruskal-Wallis H (3+ snapshot dates)",
                "n_dates": len(date_groups),
                "kruskal_h": round(float(h_dt), 4),
                "p_value": float(p_dt),
                "significant": bool(p_dt < alpha),
            }

    return {
        "budget_share_binomial": binom_res,
        "paired_khan_benchmark_wilcoxon": paired_benchmark,
        "amenity_two_sample_tests": amenity_tests,
        "survey_correlations": survey_corrs,
        "multi_date_rent_shift": date_shift,
    }


# ============================================================================
# SECTION 9: Master Hypothesis Table, Report Exporter & CLI Entrypoint
# ============================================================================
def _fmt_p(p: float | None) -> str:
    if p is None:
        return "N/A"
    if p < 0.0001:
        return "< 0.0001"
    return f"{p:.4f}"


def build_master_summary_table(results: Dict[str, Any], alpha: float = 0.05) -> List[Dict[str, str]]:
    """Consolidate all executed SDA tests into one plain-English Master Hypothesis Table."""
    rows: List[Dict[str, str]] = []

    h1 = results["h1_normality"]
    if h1.get("valid"):
        rows.append(
            {
                "id": "H1",
                "test": "Shapiro-Wilk Normality (raw vs. ln)",
                "statistic": f"W={h1['raw_shapiro_w']} -> {h1['log_shapiro_w']}",
                "p_value": f"raw {_fmt_p(h1['raw_shapiro_p'])}; ln {_fmt_p(h1['log_shapiro_p'])}",
                "effect_size": f"Skew {h1['raw_skew']} -> {h1['log_skew']}",
                "decision": "Reject Normal (Skewed)" if h1["raw_non_normal"] else "Fail to Reject Normal",
                "meaning": "Rents are right-skewed; ln(rent) improves symmetry." if h1["log_improves_normality"] else "Check distribution tails.",
            }
        )

    h2 = results["h2_two_sample"]["inner_vs_outer"]
    if h2.get("valid"):
        sig = h2["significant_mann_whitney"]
        rows.append(
            {
                "id": "H2",
                "test": "Welch t & Mann-Whitney U (Inner vs. Outer)",
                "statistic": f"t={h2['welch_t']}; U={h2['mann_whitney_u']}",
                "p_value": f"t {_fmt_p(h2['welch_p'])}; U {_fmt_p(h2['mann_whitney_p'])}",
                "effect_size": f"d={h2['cohens_d']}; r_rb={h2['rank_biserial_r']}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": f"Inner median ${h2['median_a']:,.0f} vs. Outer ${h2['median_b']:,.0f}.",
            }
        )

    h3 = results["h3_anova_property"]
    if h3.get("valid"):
        sig = h3["kruskal_p"] < alpha
        rows.append(
            {
                "id": "H3",
                "test": f"One-Way ANOVA (ln) & Kruskal-Wallis ({h3['n_groups']} types)",
                "statistic": f"F_log={h3['f_stat_log']}; H={h3['kruskal_h']}",
                "p_value": f"F {_fmt_p(h3['p_value_log'])}; H {_fmt_p(h3['kruskal_p'])}",
                "effect_size": f"eta2_log={h3['eta_squared_log']}; eps2={h3['epsilon_squared_kw']}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": "Property type strongly drives monthly rent differences." if sig else "No significant property-type rent gap.",
            }
        )

    h4_block = results["h4_categorical"]
    if h4_block.get("valid"):
        active_h4 = h4_block.get("cochran_fallback_2x3") or h4_block["primary"]
        lbl = "Chi-Square (2x3 Collapsed - Cochran Safe)" if "cochran_fallback_2x3" in h4_block else "Chi-Square (Zone x Tier)"
        sig = active_h4["significant"]
        rows.append(
            {
                "id": "H4",
                "test": lbl,
                "statistic": f"chi2={active_h4['chi2']} (df={active_h4['dof']})",
                "p_value": _fmt_p(active_h4["p_value"]),
                "effect_size": f"Cramer V={active_h4['cramers_v']}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": "Location zone and affordability tier are associated." if sig else "No clear zone-tier association in current sample.",
            }
        )

    h5_ols = results["h5_regression"].get("simple_ols_area_to_rent", {})
    if h5_ols:
        sig = h5_ols["p_value"] < alpha
        rows.append(
            {
                "id": "H5a",
                "test": "Simple OLS (area_sqm -> rent)",
                "statistic": f"slope=+${h5_ols['slope']}/m2",
                "p_value": _fmt_p(h5_ols["p_value"]),
                "effect_size": f"r={h5_ols['pearson_r']}; R2={h5_ols['r_squared']}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": f"Floor size alone explains {h5_ols['r_squared']*100:.1f}% of rent variance.",
            }
        )

    h5_multi = results["h5_regression"].get("multiple_log_regression", {})
    if h5_multi.get("valid"):
        sig = h5_multi["f_p_value"] < alpha
        rows.append(
            {
                "id": "H5b",
                "test": f"Multiple Log-OLS ({h5_multi['k_predictors']} features)",
                "statistic": f"F={h5_multi['f_stat']}; max VIF={h5_multi['max_vif']}",
                "p_value": _fmt_p(h5_multi["f_p_value"]),
                "effect_size": f"R2={h5_multi['r_squared']}; Adj R2={h5_multi['adj_r_squared']}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": f"Combined features explain {h5_multi['adj_r_squared']*100:.1f}% of ln(rent) variance.",
            }
        )

    bench = results["benchmarks_and_growth"]["paired_khan_benchmark_wilcoxon"]
    if bench.get("valid"):
        sig = bench["significant"]
        rows.append(
            {
                "id": "B1",
                "test": f"Paired Wilcoxon vs. Market Benchmark ({bench['n_khans_tested']} Khans)",
                "statistic": f"W={bench['wilcoxon_stat']}; med gap=${bench['median_gap_usd']:+,.0f}",
                "p_value": _fmt_p(bench["p_value"]),
                "effect_size": f"mean gap=${bench['mean_gap_usd']:+,.0f}",
                "decision": f"Reject H0 (p < {alpha})" if sig else f"Fail to Reject H0 (p >= {alpha})",
                "meaning": "Live portal medians differ from market benchmarks." if sig else "Live medians align with market benchmarks.",
            }
        )

    return rows


def run_full_sda_suite(
    df: pd.DataFrame,
    alpha: float = 0.05,
    pricing_view: str = "all",
    source_backend: str = "In-Memory DataFrame",
) -> Dict[str, Any]:
    """Execute all 8 analytical sections cleanly on any conforming Star Schema DataFrame."""
    work = df if "active_rent_usd" in df.columns else prepare_active_rent(df, pricing_view=pricing_view)

    results: Dict[str, Any] = {
        "metadata": {
            "run_date": date.today().isoformat(),
            "source_backend": source_backend,
            "pricing_view": pricing_view,
            "alpha": alpha,
        },
        "readiness": audit_variable_readiness(work),
        "univariate_and_outliers": run_univariate_and_outlier_audit(work),
        "h1_normality": run_normality_suite(work["active_rent_usd"], alpha=alpha),
        "h2_two_sample": run_zone_two_sample_suite(work, alpha=alpha),
        "h3_anova_property": run_multigroup_anova_suite(work, group_col="property_type", alpha=alpha),
        "h4_categorical": run_categorical_association_suite(work, alpha=alpha),
        "h5_regression": run_correlation_and_regression_suite(work, alpha=alpha),
        "benchmarks_and_growth": run_benchmark_and_growth_suite(work, alpha=alpha),
    }
    results["master_table"] = build_master_summary_table(results, alpha=alpha)
    return results


def render_markdown_report(results: Dict[str, Any]) -> str:
    """Format full SDA run results into a clean, presentation-ready Markdown report."""
    meta = results["metadata"]
    ready = results["readiness"]
    u = results["univariate_and_outliers"]["active_summary"]
    mad = results["univariate_and_outliers"]["mad_outliers"]

    lines: List[str] = [
        "# Statistical Data Analysis (SDA) Automated Report",
        f"- **Run Date:** `{meta['run_date']}`",
        f"- **Data Source:** `{meta['source_backend']}`",
        f"- **Pricing View:** `{meta['pricing_view']}` | **Significance Level:** `alpha = {meta['alpha']}`",
        f"- **Dataset Coverage:** `{ready['n_rows']}` rows · `{ready['n_khans']}` Khans · `{ready['n_property_types']}` property types · `{ready['n_dates']}` snapshot date(s)",
        "",
        "## 1. Master Hypothesis Decision Table",
        "",
        "| ID | Test | Statistic | p-value | Effect Size | Decision | Plain-English Meaning |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for row in results["master_table"]:
        lines.append(
            f"| **{row['id']}** | {row['test']} | `{row['statistic']}` | `{row['p_value']}` | "
            f"`{row['effect_size']}` | {row['decision']} | {row['meaning']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Univariate & Outlier Sensitivity",
            f"- **Active Summary:** Mean `${u.get('mean', 0):,.2f}` (95% CI `${u.get('ci_95_low', 0):,.2f}`–`${u.get('ci_95_high', 0):,.2f}`), "
            f"Median `${u.get('median', 0):,.2f}`, IQR `${u.get('iqr', 0):,.2f}`, Skewness `{u.get('skewness', 0)}`, Sturges `k={u.get('sturges_k', 0)}`",
            f"- **Modified Z-Score (MAD) Outliers (`|M| > 3.5`):** `{mad['mad_outlier_count']}` (`{mad['mad_outlier_pct']}%`, MAD=`${mad['mad']:,.2f}`)",
            "",
            "## 3. Growth-Adaptive Status",
            f"- **Testable Amenities (`>=5 True & >=5 False`):** `{ready['testable_amenities'] or 'None yet'}`",
            f"- **Skipped Low-Variance Amenities:** `{ready['skipped_amenities']}`",
            f"- **Phase-2 Student Survey Tests Active:** `{ready['survey_ready']}`",
            f"- **Multi-Date Time Drift Tests Active:** `{ready['multi_date_ready']}`",
            "",
        ]
    )

    h3 = results["h3_anova_property"]
    if h3.get("valid") and h3.get("posthoc_tukey_log"):
        lines.extend(
            [
                "## 4. H3 Post-Hoc Pairwise Differences (Tukey HSD on `ln(rent)`)",
                "| Property Pair | Log Mean Diff | Adjusted p-value | Significant |",
                "| :--- | :---: | :---: | :---: |",
            ]
        )
        for p in h3["posthoc_tukey_log"]:
            lines.append(
                f"| {p['pair']} | `{p['log_mean_diff']}` | `{_fmt_p(p['p_adj'])}` | `{p['significant']}` |"
            )
        lines.append("")

    multi = results["h5_regression"].get("multiple_log_regression", {})
    if multi.get("valid"):
        diag = multi["diagnostics"]
        lines.extend(
            [
                f"## 5. H5 Multiple Log-Regression (`ln(rent)`, baseline=`{multi['reference_property_type']}`)",
                f"- **Fit:** `R² = {multi['r_squared']}` · `Adj R² = {multi['adj_r_squared']}` · `F = {multi['f_stat']}` (`p = {_fmt_p(multi['f_p_value'])}`) · `max VIF = {multi['max_vif']}`",
                f"- **Diagnostics:** Residual Shapiro `p = {_fmt_p(diag['residual_shapiro_p'])}` (`normal={diag['residuals_normal']}`) · "
                f"Breusch-Pagan `p = {_fmt_p(diag['breusch_pagan_p'])}` (`homoscedastic={diag['homoscedastic']}`) · "
                f"Cook's D influential points (`>{diag['cooks_d_threshold']}`): `{diag['influential_points_count']}`",
                "",
                "| Term | Beta | t-stat | p-value | Approx % Effect | VIF |",
                "| :--- | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for c in multi["coefficients"]:
            pct = f"{c['approx_pct_effect']:+.1f}%" if c["approx_pct_effect"] is not None else "—"
            vif = str(c["vif"]) if c["vif"] is not None else "—"
            lines.append(
                f"| `{c['term']}` | `{c['beta']}` | `{c['t_stat']}` | `{_fmt_p(c['p_value'])}` | `{pct}` | `{vif}` |"
            )
        lines.append("")

    return "\n".join(lines)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, pd.DataFrame):
        return obj.to_dict("records")
    return str(obj)


def export_sda_report(results: Dict[str, Any], out_dir: Path = DATA_PROCESSED_DIR) -> Dict[str, Path]:
    """Write dated Markdown & JSON SDA reports to `data/processed/`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    run_date = results["metadata"]["run_date"]
    md_path = out_dir / f"sda_report_{run_date}.md"
    json_path = out_dir / f"sda_results_{run_date}.json"

    md_path.write_text(render_markdown_report(results), encoding="utf-8")
    json_path.write_text(json.dumps(results, indent=2, default=_json_default), encoding="utf-8")
    logger.info("Exported SDA reports -> %s & %s", md_path, json_path)
    return {"markdown": md_path, "json": json_path}


def print_console_report(results: Dict[str, Any]) -> None:
    """Print clean console summary of all SDA test outcomes."""
    print(render_markdown_report(results))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full adaptive Statistical Data Analysis (SDA) suite.")
    parser.add_argument("--source", choices=["auto", "powerbi", "postgres"], default="auto")
    parser.add_argument("--pricing-view", choices=["all", "capped", "no_outliers"], default="all")
    parser.add_argument("--alpha", type=float, default=0.05, help="Significance threshold (default: 0.05)")
    parser.add_argument("--export", action="store_true", help="Export Markdown and JSON reports to data/processed/")
    parser.add_argument("--export-dir", type=Path, default=DATA_PROCESSED_DIR)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    df, backend = load_sda_dataset(source=args.source, pricing_view=args.pricing_view)
    results = run_full_sda_suite(df, alpha=args.alpha, pricing_view=args.pricing_view, source_backend=backend)
    print_console_report(results)

    if args.export:
        paths = export_sda_report(results, out_dir=args.export_dir)
        print(f"Saved reports: {paths['markdown']} | {paths['json']}")


if __name__ == "__main__":
    main()
