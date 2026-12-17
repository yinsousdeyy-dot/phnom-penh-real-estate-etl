"""Pytest validation suite for the modular, growth-adaptive SDA Test Runner."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.analysis.run_sda_tests import (
    export_sda_report,
    load_sda_dataset,
    run_full_sda_suite,
)
from src.extract.generate_sample_data import (
    generate_dirty_web_listings,
    generate_student_survey_excel,
)
from src.extract.load_survey import normalize_survey_headers, strip_survey_pii
from src.load.export_powerbi import export_star_schema_files
from src.transform.clean_merge import align_and_merge_sources, align_web_listings
from src.transform.quality_rules import apply_all_quality_rules


def test_full_sda_suite_and_report_export(tmp_path: Path):
    batch_date = "2026-12-10"
    raw_web = generate_dirty_web_listings(n_rows=220, batch_date=batch_date, seed=21)
    clean = apply_all_quality_rules(align_web_listings(raw_web, fallback_date=batch_date))

    # Export to Star Schema CSVs and verify load_sda_dataset reads them cleanly
    export_star_schema_files(df_clean=clean, output_dir=tmp_path)
    df_loaded, backend = load_sda_dataset(source="powerbi", pricing_view="all", csv_dir=tmp_path)
    assert len(df_loaded) == len(clean)
    assert "Power BI Star Schema CSV" in backend

    res = run_full_sda_suite(df_loaded, alpha=0.05, pricing_view="all", source_backend=backend)

    # Section 1 & 2: Readiness + Univariate + MAD + Sensitivity
    assert res["readiness"]["n_rows"] == len(clean)
    assert set(res["univariate_and_outliers"]["sensitivity"].keys()) == {"all", "capped", "no_outliers"}
    assert res["univariate_and_outliers"]["mad_outliers"]["mad"] > 0

    # Section 3: H1 Normality
    h1 = res["h1_normality"]
    assert h1["valid"] is True
    assert h1["dagostino_raw"]["valid"] is True
    assert "statistic" in h1["anderson_raw"]

    # Section 4: H2 Two-Sample
    h2 = res["h2_two_sample"]["inner_vs_outer"]
    assert h2["valid"] is True
    assert -1.0 <= h2["rank_biserial_r"] <= 1.0
    assert res["h2_two_sample"]["sensitivity_no_outliers"]["valid"] is True
    assert res["h2_two_sample"]["portal_comparison"]["valid"] is True

    # Section 5: H3 Multi-Group ANOVA + Post-Hoc
    h3 = res["h3_anova_property"]
    assert h3["valid"] is True
    assert 0.0 <= h3["eta_squared_log"] <= 1.0
    assert 0.0 <= h3["epsilon_squared_kw"] <= 1.0
    assert len(h3["posthoc_tukey_log"]) >= 1
    assert len(h3["posthoc_mann_bonferroni"]) == len(h3["posthoc_tukey_log"])

    # Section 6: H4 Categorical + GoF
    h4 = res["h4_categorical"]
    assert h4["valid"] is True
    assert h4["khan_supply_goodness_of_fit"]["valid"] is True

    # Section 7: H5 Correlation + Simple OLS + Multiple Log-Regression + Diagnostics
    h5 = res["h5_regression"]
    assert len(h5["correlations"]) >= 4
    assert h5["simple_ols_area_to_rent"]["n"] == len(clean)
    multi = h5["multiple_log_regression"]
    assert multi["valid"] is True
    assert 0.0 <= multi["r_squared"] <= 1.0
    assert multi["adj_r_squared"] <= multi["r_squared"] + 1e-6
    assert multi["max_vif"] >= 1.0
    assert "breusch_pagan_p" in multi["diagnostics"]
    assert "influential_points_count" in multi["diagnostics"]

    # Section 8 & 9: Benchmarks + Master Table + Markdown/JSON Export
    assert res["benchmarks_and_growth"]["budget_share_binomial"]["valid"] is True
    assert res["benchmarks_and_growth"]["paired_khan_benchmark_wilcoxon"]["valid"] is True
    assert len(res["master_table"]) >= 6

    exported = export_sda_report(res, out_dir=tmp_path)
    assert exported["markdown"].exists() and exported["markdown"].stat().st_size > 200
    assert exported["json"].exists()
    parsed = json.loads(exported["json"].read_text(encoding="utf-8"))
    assert parsed["readiness"]["n_rows"] == len(clean)


def test_growth_adaptation_auto_unlocks_survey_dates_and_amenities(tmp_path: Path):
    """Verify runner skips zero-variance flags and auto-unlocks Phase-2 survey + multi-date tests."""
    raw_web = generate_dirty_web_listings(n_rows=140, batch_date="2026-12-10", seed=33)
    survey_xlsx = tmp_path / "survey.xlsx"
    raw_survey = generate_student_survey_excel(survey_xlsx, n_rows=60, batch_date="2026-12-10", seed=44)
    sanitized_survey = normalize_survey_headers(strip_survey_pii(raw_survey))

    merged = align_and_merge_sources(raw_web, sanitized_survey, batch_date="2026-12-10")
    clean = apply_all_quality_rules(merged)

    # Force has_wifi to constant False (should skip) while keeping has_aircon varied (should run)
    clean["has_wifi"] = False
    clean["has_aircon"] = [i % 2 == 0 for i in range(len(clean))]
    # Force 2+ dates to verify multi-date drift auto-unlocks
    clean.loc[clean.index[:50], "listing_date"] = "2026-12-01"
    clean.loc[clean.index[50:], "listing_date"] = "2026-12-10"

    res = run_full_sda_suite(clean, alpha=0.05, pricing_view="all", source_backend="Growth Test")

    ready = res["readiness"]
    assert ready["survey_ready"] is True
    assert ready["multi_date_ready"] is True
    assert "has_wifi" in ready["skipped_amenities"]
    assert "has_aircon" in ready["testable_amenities"]

    # Phase-2 Web vs. Survey test auto-unlocked
    assert res["h2_two_sample"]["web_vs_survey"]["valid"] is True

    # Auto-unlocked amenity, survey correlation & multi-date shift tests
    growth = res["benchmarks_and_growth"]
    assert "has_aircon" in growth["amenity_two_sample_tests"]
    assert "has_wifi" not in growth["amenity_two_sample_tests"]
    assert "commute_minutes" in growth["survey_correlations"]
    assert "satisfaction_rating" in growth["survey_correlations"]
    assert growth["multi_date_rent_shift"]["valid"] is True
