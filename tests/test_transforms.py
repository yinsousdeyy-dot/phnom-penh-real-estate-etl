"""Automated Pytest validation suite for Phnom Penh Real Estate ETL & Dashboard Analytics."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from dashboard.stats_analysis import (
    check_normality_and_log_transform,
    compute_univariate_summary,
    run_anova_property_types,
    run_chisquare_independence,
    run_ols_regression,
    run_welch_ttest_zones,
    sturges_bins,
)
from dashboard.theme import (
    AFFORDABILITY_COLORS,
    CADT_FOCAL_KHANS,
    FOCAL_BLUE,
    FURNISHING_COLORS,
    MUTED_SLATE,
    NEGATIVE_ACCENT,
    POSITIVE_ACCENT,
    PROPERTY_TYPE_COLORS,
    TEXT_INK,
    TEXT_MUTED,
    contrast_ratio,
    render_listing_card_html,
)
from scripts.setup_env import build_env_values
from src.config import OFFICIAL_14_KHANS
from src.extract.generate_sample_data import (
    generate_dirty_web_listings,
    generate_student_survey_excel,
)
from src.extract.load_survey import PII_COLUMNS, normalize_survey_headers, strip_survey_pii
from src.extract.scrape_portals import strip_pii, validate_raw_extract
from src.load.export_powerbi import build_star_schema_tables, export_star_schema_files
from src.transform.clean_merge import (
    align_web_listings,
    parse_area_sqm,
    parse_bedrooms,
    parse_price_to_usd,
    scrub_amenities_text,
    standardize_furnishing,
    standardize_khan,
    standardize_property_type,
)
from src.transform.quality_rules import (
    apply_all_quality_rules,
    deduplicate_listings,
    detect_outliers_and_cap,
    engineer_features,
)


# ---------------------------------------------------------------------------
# 1. Currency & Numeric Parsing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("$450/month", 450.0),
        ("1,200 USD", 1200.0),
        ("$ 320.50 / mo", 320.5),
        ("1,620,000 KHR/month", 400.0),
        ("810000 riel", 200.0),
        ("KHR 405,000", 100.0),
        ("Contact Agent", None),
        ("Negotiable", None),
        ("-999", None),
        ("N/A", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_price_to_usd(raw, expected):
    assert parse_price_to_usd(raw, khr_rate=4050.0) == expected


def test_parse_area_and_bedrooms():
    assert parse_area_sqm("45.5 sqm") == 45.5
    assert parse_area_sqm("120 m2") == 120.0
    assert parse_area_sqm("-999") is None
    assert parse_bedrooms("2 bedrooms") == 2
    assert parse_bedrooms("Studio") == 0
    assert parse_bedrooms("-1") is None


# ---------------------------------------------------------------------------
# 2. 14 Official Phnom Penh Khans Metadata & Standardization
# ---------------------------------------------------------------------------
def test_official_14_khans_metadata():
    assert len(OFFICIAL_14_KHANS) == 14
    for khan, meta in OFFICIAL_14_KHANS.items():
        assert "urban_zone" in meta
        assert "distance_to_cadt_km" in meta
        assert 11.4 <= float(meta["latitude"]) <= 11.75, khan
        assert 104.7 <= float(meta["longitude"]) <= 105.05, khan
        assert float(meta["benchmark_median_usd"]) > 100.0, khan


@pytest.mark.parametrize(
    "raw_loc,expected",
    [
        ("TK", "Tuol Kouk"),
        ("Toul Kork", "Tuol Kouk"),
        ("  toulkork  ", "Tuol Kouk"),
        ("BKK1", "Boeng Keng Kang"),
        ("BKK 1", "Boeng Keng Kang"),
        ("Boeung Keng Kang", "Boeng Keng Kang"),
        ("7 Makara", "Prampir Makara"),
        ("Prek Leap", "Chroy Changvar"),
        ("Near Prek Leap, Phnom Penh", "Chroy Changvar"),
        ("Chamkarmon", "Chamkar Mon"),
        ("Russei Keo", "Russey Keo"),
        ("Ruessei Kaev, Phnom Penh", "Russey Keo"),
        ("Chrouy Changva, Phnom Penh", "Chroy Changvar"),
        ("Saensokh, Phnom Penh", "Sen Sok"),
        ("Por Senchey", "Pou Senchey"),
        ("Meanchey", "Mean Chey"),
        ("Kambol", "Kamboul"),
        ("Unknown Mars District", None),
        ("", None),
    ],
)
def test_standardize_khan(raw_loc, expected):
    assert standardize_khan(raw_loc) == expected


def test_standardize_property_and_furnishing():
    assert standardize_property_type("Student Room") == "Student Room"
    assert standardize_property_type("Luxury Condo") == "Condominium"
    assert standardize_property_type("Twin Villa Borey") == "Borey/House"
    assert standardize_furnishing("fully furnished") == "Fully Furnished"
    assert standardize_furnishing("Partially Furnished") == "Semi-Furnished"
    assert standardize_furnishing("Unfurnished") == "Unfurnished"
    assert standardize_furnishing("N/A") is None


# ---------------------------------------------------------------------------
# 3. PII Stripping, Text Scrubbing & Raw Validation
# ---------------------------------------------------------------------------
def test_pii_stripping_and_amenity_scrubbing():
    raw_text = "<b>Free WiFi, Aircon, 24/7 Security</b> 🔥 Call 012 345 678 or broker@mail.kh"
    stripped = strip_pii(raw_text)
    assert "012 345 678" not in stripped
    assert "broker@mail.kh" not in stripped

    scrubbed = scrub_amenities_text(stripped)
    assert "<b>" not in scrubbed
    assert "🔥" not in scrubbed
    assert "free wifi" in scrubbed
    assert "aircon" in scrubbed


def test_survey_pii_columns_removed(tmp_path: Path):
    xlsx_path = tmp_path / "survey.xlsx"
    df_raw = generate_student_survey_excel(xlsx_path, n_rows=20, batch_date="2026-11-26")
    assert "student_name" in df_raw.columns
    assert "phone_number" in df_raw.columns

    df_sanitized = strip_survey_pii(df_raw)
    remaining = {c.lower() for c in df_sanitized.columns}
    assert remaining.isdisjoint(PII_COLUMNS)


def test_google_form_question_header_mapping():
    raw_google_form = pd.DataFrame(
        [
            {
                "Timestamp": "2026-11-26 09:30:00",
                "Email Address": "student@cadt.edu.kh",
                "Current Khan of residence": "Prek Leap",
                "Property type": "Student Room",
                "Monthly rental budget in USD": "$140",
                "Approximate floor area (sqm)": "20 sqm",
                "Number of bedrooms": 1,
                "Furnishing status": "Semi-Furnished",
                "Top 3 required amenities": "Free WiFi, Aircon, Parking",
                "Commute time to CADT (minutes)": 12,
                "Satisfaction with current housing (1-5)": 4,
            }
        ]
    )
    sanitized = strip_survey_pii(raw_google_form)
    assert "Email Address" not in sanitized.columns
    mapped = normalize_survey_headers(sanitized)
    for expected in [
        "submitted_date",
        "khan_name",
        "house_type",
        "survey_rent",
        "room_dimension",
        "room_count",
        "furnishing_status",
        "amenities_selected",
        "commute_minutes",
        "satisfaction_rating",
    ]:
        assert expected in mapped.columns


def test_validate_raw_extract(tmp_path: Path):
    csv_path = tmp_path / "raw.csv"
    df = generate_dirty_web_listings(n_rows=15, batch_date="2026-11-26", seed=3)
    df.to_csv(csv_path, index=False)
    summary = validate_raw_extract(csv_path)
    assert summary["total_rows"] == len(df)
    assert len(summary["portals"]) >= 1


# ---------------------------------------------------------------------------
# 4. Deduplication, IQR Outlier Detection & Feature Engineering
# ---------------------------------------------------------------------------
def test_deduplication_keeps_latest_listing():
    df = pd.DataFrame(
        [
            {
                "district_khan": "Tuol Kouk",
                "property_type": "Condominium",
                "monthly_rent_usd": 500.0,
                "area_sqm": 45.0,
                "bedrooms": 1,
                "source_type": "Secondary Web Scrape",
                "listing_date": "2026-11-01",
            },
            {
                "district_khan": "Tuol Kouk",
                "property_type": "Condominium",
                "monthly_rent_usd": 500.0,
                "area_sqm": 45.0,
                "bedrooms": 1,
                "source_type": "Secondary Web Scrape",
                "listing_date": "2026-11-15",
            },
        ]
    )
    deduped = deduplicate_listings(df)
    assert len(deduped) == 1
    assert deduped.loc[0, "listing_date"] == "2026-11-15"


def test_iqr_outlier_flagging_and_capping():
    rents = [150, 180, 200, 220, 250, 270, 300, 320, 350, 380, 400, 420, 8500]
    df = pd.DataFrame(
        {
            "district_khan": ["Chroy Changvar"] * len(rents),
            "property_type": ["Studio/Apartment"] * len(rents),
            "monthly_rent_usd": [float(r) for r in rents],
            "area_sqm": [35.0] * len(rents),
            "bedrooms": [1] * len(rents),
            "source_type": ["Secondary Web Scrape"] * len(rents),
            "listing_date": ["2026-11-26"] * len(rents),
            "amenities_text": ["free wifi, aircon, parking, 24/7 security"] * len(rents),
        }
    )
    flagged = detect_outliers_and_cap(df)
    assert bool(flagged.loc[len(rents) - 1, "is_outlier"]) is True
    assert bool(flagged.loc[0, "is_outlier"]) is False
    assert flagged.loc[len(rents) - 1, "monthly_rent_capped"] < 8500.0

    engineered = engineer_features(flagged)
    assert engineered.loc[0, "affordability_tier"] == "Budget"
    assert engineered.loc[len(rents) - 1, "affordability_tier"] == "Luxury"
    assert bool(engineered.loc[0, "has_wifi"]) is True
    assert bool(engineered.loc[0, "has_aircon"]) is True
    assert bool(engineered.loc[0, "has_parking"]) is True
    assert bool(engineered.loc[0, "has_security"]) is True
    assert engineered.loc[0, "price_per_sqm"] == round(150.0 / 35.0, 2)


# ---------------------------------------------------------------------------
# 5. Star Schema Export, Setup Env & Statistical Inference
# ---------------------------------------------------------------------------
def test_end_to_end_cleaning_and_star_schema_export(tmp_path: Path):
    batch_date = "2026-11-26"
    df_web = generate_dirty_web_listings(n_rows=200, batch_date=batch_date, seed=7)

    run1 = apply_all_quality_rules(align_web_listings(df_web, fallback_date=batch_date))
    run2 = apply_all_quality_rules(align_web_listings(df_web, fallback_date=batch_date))

    assert len(run1) > 150
    assert run1["district_khan"].isna().sum() == 0
    assert run1["monthly_rent_usd"].isna().sum() == 0
    assert run1["area_sqm"].isna().sum() == 0
    assert run1["furnishing_status"].isna().sum() == 0
    assert set(run1["source_type"].unique()) == {"Secondary Web Scrape"}
    assert set(run1["district_khan"].unique()).issubset(set(OFFICIAL_14_KHANS.keys()))
    assert run1["listing_hash"].is_unique
    assert len(run1) == len(run2)
    assert set(run1["listing_hash"]) == set(run2["listing_hash"])

    tables = build_star_schema_tables(run1)
    assert len(tables["dim_location"]) == 14
    assert len(tables["fact_rental_listings"]) == len(run1)
    assert tables["fact_rental_listings"]["location_key"].isin(tables["dim_location"]["location_key"]).all()
    assert tables["fact_rental_listings"]["property_type_key"].isin(tables["dim_property_type"]["property_type_key"]).all()
    assert tables["fact_rental_listings"]["date_key"].isin(tables["dim_date"]["date_key"]).all()
    assert tables["fact_rental_listings"]["source_key"].isin(tables["dim_source"]["source_key"]).all()

    written = export_star_schema_files(df_clean=run1, output_dir=tmp_path)
    assert len(written) == 7
    for p in written.values():
        assert p.exists() and p.stat().st_size > 0


def test_statistical_analysis_functions():
    df_web = generate_dirty_web_listings(n_rows=200, batch_date="2026-11-26", seed=17)
    clean = apply_all_quality_rules(align_web_listings(df_web, fallback_date="2026-11-26"))
    clean["active_rent_usd"] = clean["monthly_rent_usd"]

    assert sturges_bins(128) == 8
    univ = compute_univariate_summary(clean["active_rent_usd"])
    assert univ["n"] == len(clean)
    assert univ["q1"] <= univ["median"] <= univ["q3"]

    norm_metrics, qq_r, qq_l = check_normality_and_log_transform(clean["active_rent_usd"])
    assert norm_metrics["n"] == len(clean)
    assert len(qq_r) == len(clean) and len(qq_l) == len(clean)

    welch = run_welch_ttest_zones(clean)
    assert welch["valid"] is True and 0.0 <= welch["welch_p"] <= 1.0

    anova = run_anova_property_types(clean)
    assert anova["valid"] is True and 0.0 <= anova["p_value_raw"] <= 1.0

    chi = run_chisquare_independence(clean)
    assert chi["valid"] is True and 0.0 <= chi["cramers_v"] <= 1.0

    ols = run_ols_regression(clean["area_sqm"], clean["active_rent_usd"])
    assert -1.0 <= ols["pearson_r"] <= 1.0 and 0.0 <= ols["r_squared"] <= 1.0


def test_setup_env_generates_valid_keys():
    vals = build_env_values({"POSTGRES_PASSWORD": "change_me_strong_password"}, regenerate=False)
    assert vals["SCRAPE_MODE"] == "live"
    assert len(vals["AIRFLOW__CORE__FERNET_KEY"]) == 44
    assert len(vals["AIRFLOW__WEBSERVER__SECRET_KEY"]) == 64
    assert not vals["POSTGRES_PASSWORD"].startswith("change_me")


def test_dashboard_theme_cards_and_workspace_skills():
    assert len(CADT_FOCAL_KHANS) == 4
    assert MUTED_SLATE == "#64748B"
    assert FURNISHING_COLORS["Unfurnished"] == "#3B82F6"

    card_html = render_listing_card_html(
        image_url="https://example.com/room.jpg",
        title='Nice Studio <script>alert("xss")</script>',
        khan="Chroy Changvar",
        prop_type="Student Room",
        rent_usd=180.0,
        area_sqm=24.0,
        ppsqm=7.5,
        furnishing="Semi-Furnished",
    )
    assert '<article class="pp-listing-card"><img src="https://example.com/room.jpg"' in card_html
    assert "<script>" not in card_html
    assert "&lt;script&gt;" in card_html


def test_palette_contrast_meets_wcag():
    """Chart colours need >= 3:1 on white; text colours need >= 4.5:1 (CADT colour rule)."""
    chart_colors = {
        **PROPERTY_TYPE_COLORS,
        **FURNISHING_COLORS,
        **AFFORDABILITY_COLORS,
        "focal": FOCAL_BLUE,
        "muted": MUTED_SLATE,
        "above": POSITIVE_ACCENT,
        "below": NEGATIVE_ACCENT,
    }
    for name, hex_color in chart_colors.items():
        assert contrast_ratio(hex_color) >= 3.0, f"{name} {hex_color} is below 3:1"
    for hex_color in (TEXT_INK, TEXT_MUTED):
        assert contrast_ratio(hex_color) >= 4.5, f"text {hex_color} is below 4.5:1"
    # White text on the hero gradient stops
    for stop in ("#0B1F4B", "#1E3A8A", "#0F766E"):
        assert contrast_ratio("#FFFFFF", stop) >= 4.5, f"hero stop {stop} is below 4.5:1"
