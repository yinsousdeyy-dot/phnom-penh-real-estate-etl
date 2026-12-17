"""Stage 2 (Steps 1–3): Schema alignment, currency/numeric parsing, Khan mapping, and text scrubbing."""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from src.config import KHAN_ALIASES, KHR_TO_USD_RATE, OFFICIAL_14_KHANS

logger = logging.getLogger(__name__)

NULL_TOKENS = {
    "",
    "none",
    "null",
    "nan",
    "n/a",
    "na",
    "-",
    "--",
    "-999",
    "9999",
    "-1",
    "contact agent",
    "contact for price",
    "negotiable",
    "tbd",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
PHONE_RE = re.compile(r"(?:\+?855[\s\-]?|0)(?:\d[\s\-]?){7,9}\d")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
NUMBER_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)")
NON_ASCII_PUNCT_RE = re.compile(r"[^a-z0-9,\s/]")
MULTI_SPACE_RE = re.compile(r"\s+")

# Common Khmer housing amenity keywords normalized to English before ASCII scrubbing
KHMER_AMENITY_MAP: dict[str, str] = {
    "ម៉ាស៊ីនត្រជាក់": " aircon ",
    "ម៉ាសុិនត្រជាក់": " aircon ",
    "វ៉ាយហ្វាយ": " wifi ",
    "អ៊ីនធឺណិត": " wifi ",
    "អុីនធឺណិត": " wifi ",
    "អ៊ីនធឺណេត": " wifi ",
    "ចំណតឡាន": " parking ",
    "ចំណតម៉ូតូ": " parking moto ",
    "ចំណត": " parking ",
    "កន្លែងចត": " parking ",
    "សន្តិសុខ": " security ",
    "កាមេរ៉ាសុវត្ថិភាព": " cctv security ",
    "កាមេរ៉ា": " cctv ",
}

# Pre-sort aliases longest-first so substring matching avoids partial collisions
_SORTED_ALIASES = sorted(KHAN_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True)


def _is_null_token(value: object) -> bool:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return True
    return str(value).strip().lower() in NULL_TOKENS


def parse_price_to_usd(value: object, khr_rate: float = KHR_TO_USD_RATE) -> Optional[float]:
    """Parse messy USD/KHR price strings into a standardized USD float."""
    if _is_null_token(value):
        return None

    raw = str(value).strip()
    lower = raw.lower()
    if lower.startswith("-"):
        return None

    match = NUMBER_RE.search(raw)
    if not match:
        return None

    amount = float(match.group(1).replace(",", ""))
    if amount <= 0:
        return None

    has_usd = ("$" in raw) or ("usd" in lower)
    is_khr = ("khr" in lower) or ("riel" in lower) or ("៛" in raw) or ((not has_usd) and amount >= 50_000)
    if is_khr:
        amount = amount / khr_rate

    return round(amount, 2)


def parse_area_sqm(value: object) -> Optional[float]:
    """Parse floor area strings like '45.5 sqm' or '60 m2' into float sqm."""
    if _is_null_token(value):
        return None
    raw = str(value).strip()
    if raw.startswith("-"):
        return None
    match = NUMBER_RE.search(raw)
    if not match:
        return None
    val = float(match.group(1).replace(",", ""))
    return round(val, 2) if val > 0 else None


def parse_bedrooms(value: object, property_type: str = "") -> Optional[int]:
    """Parse bedroom count into non-negative integer."""
    if _is_null_token(value):
        return 0 if "studio" in property_type.lower() else None
    raw = str(value).strip().lower()
    if "studio" in raw:
        return 0
    if raw.startswith("-"):
        return None
    match = re.search(r"\d+", raw)
    if not match:
        return None
    beds = int(match.group(0))
    return beds if beds >= 0 else None


def standardize_khan(raw_location: object) -> Optional[str]:
    """Map messy Phnom Penh location text/abbreviations to one of the official 14 Khans."""
    if _is_null_token(raw_location):
        return None

    cleaned = re.sub(r"[^\w\s]", " ", str(raw_location).strip().lower())
    cleaned = MULTI_SPACE_RE.sub(" ", cleaned).strip()

    if cleaned in KHAN_ALIASES:
        return KHAN_ALIASES[cleaned]

    for official in OFFICIAL_14_KHANS:
        if official.lower() == cleaned:
            return official

    for alias, official in _SORTED_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", cleaned):
            return official

    return None


def standardize_property_type(raw_type: object) -> str:
    """Normalize property types to the 5 canonical categories."""
    if _is_null_token(raw_type):
        return "Studio/Apartment"
    lower = str(raw_type).strip().lower()
    if "student" in lower or "room" in lower:
        return "Student Room"
    if "condo" in lower:
        return "Condominium"
    if "shop" in lower:
        return "Shophouse"
    if "borey" in lower or "villa" in lower or "house" in lower:
        return "Borey/House"
    return "Studio/Apartment"


def standardize_furnishing(raw_furnishing: object) -> Optional[str]:
    """Normalize furnishing status to Unfurnished / Semi-Furnished / Fully Furnished."""
    if _is_null_token(raw_furnishing):
        return None
    lower = str(raw_furnishing).strip().lower()
    if "unfurnish" in lower or "none" in lower or "no" == lower:
        return "Unfurnished"
    if "semi" in lower or "partial" in lower:
        return "Semi-Furnished"
    if "full" in lower or "furnished" in lower:
        return "Fully Furnished"
    return None


def scrub_amenities_text(raw_text: object) -> str:
    """Clean raw amenities/description text for Word Clouds and keyword flags."""
    if _is_null_token(raw_text):
        return ""
    text = str(raw_text)
    text = HTML_TAG_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = EMAIL_RE.sub(" ", text)
    text = PHONE_RE.sub(" ", text)
    text = text.replace("[REDACTED]", " ")
    for km_term, en_token in KHMER_AMENITY_MAP.items():
        if km_term in text:
            text = text.replace(km_term, en_token)
    text = text.lower()
    text = NON_ASCII_PUNCT_RE.sub(" ", text)
    text = MULTI_SPACE_RE.sub(" ", text).strip(" ,")
    return text


def clean_listing_title(raw_title: object) -> str:
    """Sanitize raw property listing titles while keeping human-readable formatting."""
    if _is_null_token(raw_title):
        return "Phnom Penh Rental Listing"
    text = HTML_TAG_RE.sub(" ", str(raw_title))
    text = EMAIL_RE.sub("", text)
    text = PHONE_RE.sub("", text)
    text = MULTI_SPACE_RE.sub(" ", text).strip()
    return text or "Phnom Penh Rental Listing"


def clean_image_url(raw_url: object) -> str:
    """Keep valid http/https thumbnail URLs for visual inspection; return empty string otherwise."""
    if _is_null_token(raw_url):
        return ""
    url = str(raw_url).strip()
    return url if url.startswith(("http://", "https://")) else ""


def _parse_iso_date(value: object, fallback_date: str) -> str:
    if _is_null_token(value):
        return fallback_date
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return fallback_date
    return parsed.date().isoformat()


def drop_sparse_columns(df: pd.DataFrame, threshold: float = 0.60, protected: set[str] | None = None) -> pd.DataFrame:
    """Rule 2 (>60% Missing): Drop non-protected columns where missingness exceeds threshold."""
    keep_cols = protected or set()
    to_drop = []
    for col in df.columns:
        if col in keep_cols:
            continue
        null_ratio = df[col].apply(_is_null_token).mean()
        if null_ratio > threshold:
            to_drop.append(col)
    if to_drop:
        logger.info("Rule 2 (>%.0f%% empty): Dropping sparse columns %s", threshold * 100, to_drop)
        df = df.drop(columns=to_drop)
    return df


def align_web_listings(df_web: pd.DataFrame, fallback_date: str | None = None) -> pd.DataFrame:
    """Map raw web listing staging fields into the unified canonical schema."""
    ref_date = fallback_date or date.today().isoformat()
    if df_web.empty:
        return pd.DataFrame()

    work = drop_sparse_columns(
        df_web.copy(),
        threshold=0.60,
        protected={
            "data_source",
            "source_portal",
            "raw_title",
            "raw_price",
            "raw_location",
            "raw_property_type",
            "raw_bedrooms",
            "raw_area_sqm",
            "raw_furnishing",
            "raw_listing_date",
            "raw_amenities",
            "image_url",
        },
    )

    out = pd.DataFrame(index=work.index)
    out["data_source"] = "Web_Listing"
    out["source_name"] = (
        work.get("source_portal", pd.Series("Unknown Portal", index=work.index))
        .fillna("Unknown Portal")
        .astype(str)
        .str.strip()
    )
    out["source_type"] = "Secondary Web Scrape"
    out["district_khan"] = work["raw_location"].apply(standardize_khan)
    out["property_type"] = work["raw_property_type"].apply(standardize_property_type)
    out["monthly_rent_usd"] = work["raw_price"].apply(parse_price_to_usd)
    out["area_sqm"] = work["raw_area_sqm"].apply(parse_area_sqm)
    out["bedrooms"] = [
        parse_bedrooms(b, p) for b, p in zip(work["raw_bedrooms"], out["property_type"])
    ]
    out["furnishing_status"] = work["raw_furnishing"].apply(standardize_furnishing)
    out["listing_date"] = work["raw_listing_date"].apply(lambda d: _parse_iso_date(d, ref_date))
    out["listing_title"] = (
        work["raw_title"].apply(clean_listing_title)
        if "raw_title" in work.columns
        else "Phnom Penh Rental Listing"
    )
    out["image_url"] = (
        work["image_url"].apply(clean_image_url) if "image_url" in work.columns else ""
    )
    out["amenities_text"] = work["raw_amenities"].apply(scrub_amenities_text)
    out["commute_minutes"] = np.nan
    out["satisfaction_rating"] = np.nan
    return out


def align_student_survey(df_survey: pd.DataFrame, fallback_date: str | None = None) -> pd.DataFrame:
    """Map raw student survey staging fields into the unified canonical schema (for future Phase 2 survey integration)."""
    ref_date = fallback_date or date.today().isoformat()
    if df_survey.empty:
        return pd.DataFrame()

    work = drop_sparse_columns(
        df_survey.copy(),
        threshold=0.60,
        protected={
            "data_source",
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
        },
    )

    out = pd.DataFrame(index=work.index)
    out["data_source"] = "Student_Survey"
    out["source_name"] = "CADT Student Survey"
    out["source_type"] = "Primary Survey"
    out["district_khan"] = work["khan_name"].apply(standardize_khan)
    out["property_type"] = work["house_type"].apply(standardize_property_type)
    out["monthly_rent_usd"] = work["survey_rent"].apply(parse_price_to_usd)
    out["area_sqm"] = work["room_dimension"].apply(parse_area_sqm)
    out["bedrooms"] = [
        parse_bedrooms(b, p) for b, p in zip(work["room_count"], out["property_type"])
    ]
    out["furnishing_status"] = work["furnishing_status"].apply(standardize_furnishing)
    out["listing_date"] = work["submitted_date"].apply(lambda d: _parse_iso_date(d, ref_date))
    out["listing_title"] = "CADT Student Housing Survey Response"
    out["image_url"] = ""
    out["amenities_text"] = work["amenities_selected"].apply(scrub_amenities_text)
    out["commute_minutes"] = pd.to_numeric(work.get("commute_minutes"), errors="coerce")
    out["satisfaction_rating"] = pd.to_numeric(work.get("satisfaction_rating"), errors="coerce")
    return out


def align_and_merge_sources(
    df_web: pd.DataFrame,
    df_survey: pd.DataFrame,
    batch_date: str | None = None,
) -> pd.DataFrame:
    """Align both secondary web scrapes and primary student survey into a single unified DataFrame."""
    aligned_web = align_web_listings(df_web, fallback_date=batch_date)
    aligned_survey = align_student_survey(df_survey, fallback_date=batch_date)
    merged = pd.concat([aligned_web, aligned_survey], ignore_index=True)
    logger.info(
        "Aligned & merged sources: web=%d, survey=%d -> combined=%d",
        len(aligned_web),
        len(aligned_survey),
        len(merged),
    )
    return merged
