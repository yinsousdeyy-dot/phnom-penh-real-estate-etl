"""Extract and sanitize primary CADT student Google Form housing survey responses.

Automatically supports BOTH:
  - Short staging column headers (e.g., khan_name, survey_rent, room_dimension)
  - Raw Google Form export headers (full question text like "Timestamp",
    "Current Khan of residence", "Monthly rental budget in USD", etc.)
"""

from __future__ import annotations

import logging
import os
from datetime import date
from pathlib import Path
from typing import Dict

import pandas as pd

from src.config import DATA_RAW_DIR, PROJECT_ROOT, get_batch_dir
from src.extract.scrape_portals import strip_pii

logger = logging.getLogger(__name__)

# Columns that must NEVER leave extraction (student privacy / PII protection)
PII_KEYWORDS = (
    "student_name",
    "student_id",
    "full name",
    "full_name",
    "your name",
    "email",
    "phone",
    "contact",
    "telegram",
)

PII_COLUMNS = {
    "student_name",
    "student_id",
    "name",
    "full_name",
    "email",
    "email_address",
    "phone",
    "phone_number",
    "contact",
    "telegram",
}

EXPECTED_SURVEY_COLUMNS = [
    "khan_name",
    "house_type",
    "survey_rent",
    "room_dimension",
    "room_count",
    "furnishing_status",
    "submitted_date",
    "amenities_selected",
    "commute_minutes",
    "satisfaction_rating",
    "optional_notes",
]

# Keyword heuristics to auto-map raw Google Form question sentences -> staging column names
GOOGLE_FORM_HEADER_RULES: Dict[str, tuple[str, ...]] = {
    "submitted_date": ("timestamp", "submitted_date", "date"),
    "khan_name": ("khan", "district", "location", "residence"),
    "house_type": ("property type", "house_type", "housing type", "room type", "accommodation"),
    "survey_rent": ("rent", "budget", "price", "monthly cost"),
    "room_dimension": ("area", "sqm", "dimension", "size", "m2", "m²"),
    "room_count": ("bedroom", "room_count", "beds"),
    "furnishing_status": ("furnish",),
    "amenities_selected": ("amenit", "facilit"),
    "commute_minutes": ("commute", "travel time", "minutes to cadt"),
    "satisfaction_rating": ("satisfaction", "rating", "stars"),
    "optional_notes": ("note", "comment", "feedback"),
}


def _is_pii_header(col_name: str) -> bool:
    low = col_name.strip().lower()
    if low in PII_COLUMNS:
        return True
    return any(kw in low for kw in PII_KEYWORDS)


def normalize_survey_headers(df: pd.DataFrame) -> pd.DataFrame:
    """Map raw Google Form question headers into canonical staging survey column names."""
    rename_map: Dict[str, str] = {}
    used_targets = set(df.columns).intersection(EXPECTED_SURVEY_COLUMNS)

    for col in df.columns:
        low = col.strip().lower()
        if col in EXPECTED_SURVEY_COLUMNS or _is_pii_header(col):
            continue
        for target_col, keywords in GOOGLE_FORM_HEADER_RULES.items():
            if target_col in used_targets:
                continue
            if any(kw in low for kw in keywords):
                rename_map[col] = target_col
                used_targets.add(target_col)
                break

    if rename_map:
        logger.info("Mapped Google Form headers to staging schema: %s", rename_map)
        df = df.rename(columns=rename_map)
    return df


def strip_survey_pii(df: pd.DataFrame) -> pd.DataFrame:
    """Drop all PII columns and scrub phone/email patterns from text columns."""
    clean_df = df.copy()
    cols_to_drop = [col for col in clean_df.columns if _is_pii_header(str(col))]
    if cols_to_drop:
        logger.info("Stripping PII columns from student survey: %s", cols_to_drop)
        clean_df = clean_df.drop(columns=cols_to_drop)

    for col in clean_df.select_dtypes(include=["object", "string"]).columns:
        clean_df[col] = clean_df[col].apply(lambda v: strip_pii(v) if pd.notna(v) else v)

    return clean_df


def extract_student_survey(
    input_path: str | Path | None = None,
    batch_date: str | None = None,
    generate_if_missing: bool = False,
) -> Path:
    """Read Google Form Excel/CSV export, map headers, strip PII, and save to data/raw/YYYY-MM-DD/student_survey.csv."""
    run_date = batch_date or date.today().isoformat()
    raw_input = Path(
        input_path
        or os.getenv("SURVEY_INPUT_PATH", str(DATA_RAW_DIR / "student_survey_latest.xlsx"))
    )
    if not raw_input.is_absolute():
        raw_input = PROJECT_ROOT / raw_input

    if not raw_input.exists():
        if generate_if_missing:
            from src.extract.generate_sample_data import generate_student_survey_excel

            logger.warning("Survey file %s not found; generating sample Excel (test/dev only).", raw_input)
            generate_student_survey_excel(raw_input, batch_date=run_date)
        else:
            raise FileNotFoundError(
                f"Student survey file not found: {raw_input}. "
                "Export real Google Form responses or pass generate_if_missing=True only in tests."
            )

    if raw_input.suffix.lower() in {".xlsx", ".xls"}:
        df = pd.read_excel(raw_input)
    else:
        df = pd.read_csv(raw_input)

    df = strip_survey_pii(df)
    df = normalize_survey_headers(df)
    df["data_source"] = "Student_Survey"

    # Guarantee all expected staging columns exist
    for col in EXPECTED_SURVEY_COLUMNS:
        if col not in df.columns:
            df[col] = None

    ordered_cols = ["data_source"] + EXPECTED_SURVEY_COLUMNS
    df = df[ordered_cols]

    out_dir = get_batch_dir(run_date)
    out_path = out_dir / "student_survey.csv"
    df.to_csv(out_path, index=False)
    logger.info("Saved sanitized student survey snapshot -> %s (%d rows)", out_path, len(df))
    return out_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = extract_student_survey()
    print(f"Extracted student survey to: {path}")
