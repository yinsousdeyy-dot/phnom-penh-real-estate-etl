"""Statistical Data Analysis & Assumption Verification (SciPy + Pandas).

Covers:
  - Univariate summary (Mean, SD, Median, Q1, Q3, IQR, Skewness g1, 95% CI, Sturges' bins)
  - Normality & Log-Normal Transformation verification (Shapiro-Wilk + Q-Q theoretical quantiles)
  - Welch's Two-Sample t-Test + Mann-Whitney U (Inner City vs. Campus/Suburban Khans)
  - One-Way ANOVA + Kruskal-Wallis across Property Types
  - Contingency Table Chi-Square Test + Cramér's V + Cochran's expected cell assumption
  - OLS Simple Linear Regression (area_sqm -> monthly_rent)
"""

from __future__ import annotations

import math
from typing import Dict, Tuple

import numpy as np
import pandas as pd
from scipy import stats

INNER_CITY_KHANS = {
    "Boeng Keng Kang",
    "Chamkar Mon",
    "Daun Penh",
    "Prampir Makara",
    "Tuol Kouk",
}


def sturges_bins(n: int) -> int:
    """Compute optimal histogram bin count using Sturges' rule: k = ceil(1 + log2(n))."""
    if n <= 1:
        return 1
    return max(5, int(math.ceil(1.0 + math.log2(n))))


def compute_univariate_summary(series: pd.Series) -> Dict[str, float]:
    """Compute complete univariate location, spread, shape, and 95% CI metrics."""
    clean = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    n = len(clean)
    if n == 0:
        return {}

    mean_val = float(clean.mean())
    std_val = float(clean.std(ddof=1)) if n > 1 else 0.0
    se_val = std_val / math.sqrt(n) if n > 1 else 0.0
    t_crit = float(stats.t.ppf(0.975, df=n - 1)) if n > 1 else 0.0
    q1 = float(clean.quantile(0.25))
    median = float(clean.quantile(0.50))
    q3 = float(clean.quantile(0.75))
    iqr = q3 - q1

    return {
        "n": int(n),
        "mean": round(mean_val, 2),
        "std": round(std_val, 2),
        "ci_95_low": round(mean_val - t_crit * se_val, 2),
        "ci_95_high": round(mean_val + t_crit * se_val, 2),
        "min": round(float(clean.min()), 2),
        "q1": round(q1, 2),
        "median": round(median, 2),
        "q3": round(q3, 2),
        "max": round(float(clean.max()), 2),
        "iqr": round(iqr, 2),
        "lower_fence": round(max(0.0, q1 - 1.5 * iqr), 2),
        "upper_fence": round(q3 + 1.5 * iqr, 2),
        "skewness": round(float(stats.skew(clean, bias=False)), 3) if n > 2 else 0.0,
        "kurtosis": round(float(stats.kurtosis(clean, bias=False)), 3) if n > 3 else 0.0,
        "sturges_k": sturges_bins(n),
    }


def check_normality_and_log_transform(
    series: pd.Series,
) -> Tuple[Dict[str, object], pd.DataFrame, pd.DataFrame]:
    """Run Shapiro-Wilk normality checks and build Q-Q DataFrames on raw vs. ln(rent)."""
    clean = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    clean = clean[clean > 0]
    if len(clean) < 3:
        return {}, pd.DataFrame(), pd.DataFrame()

    raw_sample = clean.sample(min(len(clean), 5000), random_state=42) if len(clean) > 5000 else clean
    log_vals = np.log(raw_sample)

    w_raw, p_raw = stats.shapiro(raw_sample)
    w_log, p_log = stats.shapiro(log_vals)

    (osm_raw, osr_raw), (slope_r, int_r, _) = stats.probplot(raw_sample, dist="norm")
    (osm_log, osr_log), (slope_l, int_l, _) = stats.probplot(log_vals, dist="norm")

    qq_raw_df = pd.DataFrame(
        {
            "theoretical_q": osm_raw,
            "sample_q": osr_raw,
            "fit_line": slope_r * osm_raw + int_r,
        }
    )
    qq_log_df = pd.DataFrame(
        {
            "theoretical_q": osm_log,
            "sample_q": osr_log,
            "fit_line": slope_l * osm_log + int_l,
        }
    )

    metrics = {
        "n": int(len(raw_sample)),
        "raw_skew": round(float(stats.skew(raw_sample, bias=False)), 3),
        "raw_shapiro_w": round(float(w_raw), 4),
        "raw_shapiro_p": float(p_raw),
        "log_skew": round(float(stats.skew(log_vals, bias=False)), 3),
        "log_shapiro_w": round(float(w_log), 4),
        "log_shapiro_p": float(p_log),
    }
    return metrics, qq_raw_df, qq_log_df


def run_welch_ttest_zones(df: pd.DataFrame, rent_col: str = "active_rent_usd") -> Dict[str, object]:
    """Compare Inner City vs. Campus/Suburban Khans via Welch's t-Test and Mann-Whitney U."""
    work = df.dropna(subset=["district_khan", rent_col]).copy()
    inner = work.loc[work["district_khan"].isin(INNER_CITY_KHANS), rent_col].astype(float)
    outer = work.loc[~work["district_khan"].isin(INNER_CITY_KHANS), rent_col].astype(float)

    if len(inner) < 2 or len(outer) < 2:
        return {"valid": False, "reason": "Insufficient observations in one zone group."}

    t_stat, p_welch = stats.ttest_ind(inner, outer, equal_var=False)
    u_stat, p_mann = stats.mannwhitneyu(inner, outer, alternative="two-sided")

    return {
        "valid": True,
        "n_inner": int(len(inner)),
        "n_outer": int(len(outer)),
        "mean_inner": round(float(inner.mean()), 2),
        "median_inner": round(float(inner.median()), 2),
        "mean_outer": round(float(outer.mean()), 2),
        "median_outer": round(float(outer.median()), 2),
        "welch_t": round(float(t_stat), 4),
        "welch_p": float(p_welch),
        "mann_whitney_u": round(float(u_stat), 2),
        "mann_whitney_p": float(p_mann),
        "significant_at_05": bool(p_welch < 0.05),
    }


def run_anova_property_types(df: pd.DataFrame, rent_col: str = "active_rent_usd") -> Dict[str, object]:
    """Run One-Way ANOVA (raw & log-transformed) + Kruskal-Wallis across property types."""
    work = df.dropna(subset=["property_type", rent_col]).copy()
    groups = []
    log_groups = []
    group_stats = []

    for prop_type, grp in work.groupby("property_type"):
        vals = grp[rent_col].astype(float)
        vals = vals[vals > 0]
        if len(vals) >= 2:
            groups.append(vals.values)
            log_groups.append(np.log(vals.values))
            se = float(vals.std(ddof=1)) / math.sqrt(len(vals))
            t_crit = float(stats.t.ppf(0.975, df=len(vals) - 1))
            group_stats.append(
                {
                    "property_type": prop_type,
                    "n": int(len(vals)),
                    "mean_usd": round(float(vals.mean()), 2),
                    "ci95_usd": round(t_crit * se, 2),
                    "median_usd": round(float(vals.median()), 2),
                    "sd_usd": round(float(vals.std(ddof=1)), 2),
                }
            )

    if len(groups) < 2:
        return {"valid": False, "reason": "Need at least 2 property categories with >=2 rows."}

    f_raw, p_raw = stats.f_oneway(*groups)
    f_log, p_log = stats.f_oneway(*log_groups)
    h_stat, p_kw = stats.kruskal(*groups)

    return {
        "valid": True,
        "f_stat_raw": round(float(f_raw), 4),
        "p_value_raw": float(p_raw),
        "f_stat_log": round(float(f_log), 4),
        "p_value_log": float(p_log),
        "kruskal_h": round(float(h_stat), 4),
        "kruskal_p": float(p_kw),
        "group_summary": pd.DataFrame(group_stats).sort_values("mean_usd", ascending=False),
    }


def run_chisquare_independence(
    df: pd.DataFrame,
    row_col: str = "urban_zone",
    col_col: str = "affordability_tier",
) -> Dict[str, object]:
    """Run Chi-Square Test of Independence, Cramér's V effect size, and Cochran's expected cell check."""
    work = df.dropna(subset=[row_col, col_col]).copy()
    if work.empty:
        return {"valid": False, "reason": "No rows available for contingency test."}

    crosstab = pd.crosstab(work[row_col], work[col_col])
    if crosstab.shape[0] < 2 or crosstab.shape[1] < 2:
        return {"valid": False, "reason": "Need at least a 2x2 contingency table."}

    chi2, p_val, dof, expected = stats.chi2_contingency(crosstab)
    n_total = int(crosstab.values.sum())
    min_dim = min(crosstab.shape[0] - 1, crosstab.shape[1] - 1)
    cramers_v = math.sqrt(chi2 / (n_total * min_dim)) if n_total > 0 and min_dim > 0 else 0.0

    expected_df = pd.DataFrame(expected, index=crosstab.index, columns=crosstab.columns).round(2)
    pct_below_5 = float((expected < 5).sum() / expected.size * 100.0)
    min_expected = float(expected.min())

    return {
        "valid": True,
        "crosstab": crosstab,
        "expected": expected_df,
        "chi2": round(float(chi2), 4),
        "dof": int(dof),
        "p_value": float(p_val),
        "cramers_v": round(float(cramers_v), 4),
        "min_expected": round(min_expected, 2),
        "pct_expected_below_5": round(pct_below_5, 1),
        "cochran_assumption_met": bool(min_expected >= 1.0 and pct_below_5 <= 20.0),
    }


def run_ols_regression(x: pd.Series, y: pd.Series) -> Dict[str, float]:
    """Fit Simple Linear Regression (OLS) and return intercept, slope, Pearson r, R^2, and p-value."""
    pair = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if len(pair) < 3 or pair["x"].nunique() < 2:
        return {}

    res = stats.linregress(pair["x"].values, pair["y"].values)
    return {
        "n": int(len(pair)),
        "intercept": round(float(res.intercept), 2),
        "slope": round(float(res.slope), 2),
        "pearson_r": round(float(res.rvalue), 4),
        "r_squared": round(float(res.rvalue ** 2), 4),
        "p_value": float(res.pvalue),
        "stderr": round(float(res.stderr), 4),
    }
