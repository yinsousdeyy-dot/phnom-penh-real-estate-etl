"""Ethical Phnom Penh real estate web scraper with robots.txt, rate limiting, and PII filtering.

Live-verified HTML parsers (checked against /robots.txt and real page DOMs):
  1. Khmer24 (Apartments, Student Rooms, Houses — Phnom Penh filtered):
       card='a.post', title='p.title', price='strong.text-red-500', location='.date-location p'
  2. Realestate.com.kh (Phnom Penh rentals):
       card='article.s3-rcard', title='h2.s3-hl', price='span.s3-pr',
       location='span.s3-ad', meta='span.s3-mi'
  3. IPS Cambodia (Phnom Penh rentals, filtered strictly to /rent/ links):
       card='article.ips-property-card', title='a.no-underline',
       price='div.price', location='p.ips-property-card-location'
  4. Harbor Property:
       Client-side JavaScript SPA (2.6 KB shell on static HTTP GET); skipped cleanly
       in BeautifulSoup mode.

Strict Secondary-Source Policy:
  - Production/Airflow runs execute strictly in 'live' mode (never synthetic fallback).
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.config import (
    SCRAPE_DELAY_SECONDS,
    SCRAPE_MAX_PAGES,
    SCRAPE_MODE,
    USER_AGENT,
    get_batch_dir,
)

logger = logging.getLogger(__name__)

# Patterns stripped at extraction so no seller PII is ever written to disk
PHONE_PATTERN = re.compile(r"(?:\+?855[\s\-]?|0)(?:\d[\s\-]?){7,9}\d")
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Sale-only listing filter (drops Khmer/English "for sale" posts without hiding rental posts)
SALE_LISTING_RE = re.compile(r"\b(?:for|urgent|quick)\s+sale\b|លក់", re.IGNORECASE)
RENT_LISTING_RE = re.compile(r"\bfor\s+rent\b|\brental\b|ជួល", re.IGNORECASE)

# Per-domain robots.txt cache to avoid re-fetching the same robots.txt for multiple targets
_ROBOTS_CACHE: Dict[str, RobotFileParser | None] = {}

# Live-verified Phnom Penh rental targets
PORTAL_TARGETS = [
    {
        "name": "Khmer24",
        "parser": "khmer24",
        "default_property_type": "Studio/Apartment",
        "url_template": "https://www.khmer24.com/en/c-apartment-for-rent?location=phnom-penh&page={page}",
    },
    {
        "name": "Khmer24",
        "parser": "khmer24",
        "default_property_type": "Student Room",
        "url_template": "https://www.khmer24.com/en/c-room-for-rent?location=phnom-penh&page={page}",
    },
    {
        "name": "Khmer24",
        "parser": "khmer24",
        "default_property_type": "Borey/House",
        "url_template": "https://www.khmer24.com/en/c-house-for-rent?location=phnom-penh&page={page}",
    },
    {
        "name": "Realestate.com.kh",
        "parser": "realestate_kh",
        "default_property_type": "Studio/Apartment",
        "url_template": "https://www.realestate.com.kh/rent/phnom-penh/?page={page}",
    },
    {
        "name": "IPS Cambodia",
        "parser": "ips_cambodia",
        "default_property_type": "Studio/Apartment",
        "url_template": "https://ips-cambodia.com/properties/page/{page}/?status=for-rent&location=phnom-penh",
    },
]

PRICE_FALLBACK_RE = re.compile(
    r"(\$\s*[\d,]+(?:\.\d+)?|[\d,]+(?:\.\d+)?\s*(?:USD|KHR|riel|\$)(?:\s*/\s*(?:mo|month))?)",
    re.IGNORECASE,
)
AREA_FALLBACK_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:sqm|sq\.?m|m2|m²)", re.IGNORECASE)
BED_FALLBACK_RE = re.compile(r"(\d+)\s*(?:bed|br|bedroom)", re.IGNORECASE)

REQUIRED_RAW_COLUMNS = {
    "data_source",
    "source_portal",
    "raw_title",
    "raw_price",
    "raw_location",
    "raw_property_type",
}


def strip_pii(text: str | None) -> str | None:
    """Remove phone numbers and email addresses from extracted text."""
    if text is None:
        return None
    cleaned = PHONE_PATTERN.sub("[REDACTED]", str(text))
    cleaned = EMAIL_PATTERN.sub("[REDACTED]", cleaned)
    return cleaned.strip()


def is_sale_only_listing(title: str | None) -> bool:
    """Return True if a listing title is clearly a for-sale post and not a rental."""
    if not title:
        return False
    return bool(SALE_LISTING_RE.search(title)) and not bool(RENT_LISTING_RE.search(title))


def clear_robots_cache() -> None:
    """Clear the cached per-domain robots.txt parsers."""
    _ROBOTS_CACHE.clear()


def _build_http_session(user_agent: str = USER_AGENT) -> requests.Session:
    """Create a pooled requests.Session with retries for transient HTTP errors."""
    session = requests.Session()
    retry = Retry(
        total=3,
        connect=2,
        read=2,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET", "HEAD"}),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": user_agent, "Accept-Language": "en-US,en;q=0.9"})
    return session


def is_scraping_allowed(
    url: str,
    user_agent: str = USER_AGENT,
    session: requests.Session | None = None,
) -> bool:
    """Check a site's /robots.txt policy (cached per domain) before sending scraping requests."""
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin in _ROBOTS_CACHE:
        cached = _ROBOTS_CACHE[origin]
        return cached.can_fetch(user_agent, url) if cached is not None else False

    robots_url = f"{origin}/robots.txt"
    parser = RobotFileParser()
    http_get = session.get if session is not None else requests.get
    try:
        resp = http_get(robots_url, headers={"User-Agent": user_agent}, timeout=(5, 8))
        if resp.status_code == 404:
            parser.parse([])
            _ROBOTS_CACHE[origin] = parser
            return True
        if resp.status_code != 200:
            logger.warning("robots.txt at %s returned HTTP %s; skipping portal safely.", robots_url, resp.status_code)
            _ROBOTS_CACHE[origin] = None
            return False
        parser.parse(resp.text.splitlines())
        _ROBOTS_CACHE[origin] = parser
        return parser.can_fetch(user_agent, url)
    except requests.RequestException as exc:
        logger.warning("Could not fetch %s (%s); skipping portal safely.", robots_url, exc)
        _ROBOTS_CACHE[origin] = None
        return False


def _infer_property_type(text: str, default: str = "Studio/Apartment") -> str:
    lower = text.lower()
    if "student" in lower or "room for rent" in lower or "shared room" in lower:
        return "Student Room"
    if "condo" in lower:
        return "Condominium"
    if "shophouse" in lower or "shop house" in lower:
        return "Shophouse"
    if "borey" in lower or "villa" in lower or "house" in lower:
        return "Borey/House"
    if "studio" in lower or "apartment" in lower or "flat" in lower:
        return "Studio/Apartment"
    return default


def _extract_furnishing_hint(text: str) -> str | None:
    lower = text.lower()
    if "unfurnished" in lower:
        return "Unfurnished"
    if "semi-furnished" in lower or "semi furnished" in lower or "partially furnished" in lower:
        return "Semi-Furnished"
    if "fully furnished" in lower or "furnished" in lower:
        return "Fully Furnished"
    return None


def _parse_khmer24(soup: BeautifulSoup, target: Dict[str, str], run_date: str) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for card in soup.select("a.post"):
        title_el = card.select_one("p.title")
        price_el = card.select_one("strong.text-red-500")
        meta_ps = card.select(".date-location p")
        img_el = card.select_one("img")

        raw_title = strip_pii(title_el.get_text(" ", strip=True)) if title_el else None
        raw_price = price_el.get_text(" ", strip=True) if price_el else None
        raw_location = strip_pii(meta_ps[0].get_text(" ", strip=True)) if len(meta_ps) >= 1 else None
        meta_text = meta_ps[1].get_text(" ", strip=True) if len(meta_ps) >= 2 else ""

        if (not raw_title and not raw_price) or is_sale_only_listing(raw_title):
            continue

        combined = f"{raw_title or ''} {meta_text}"
        m_bed = BED_FALLBACK_RE.search(combined)
        m_area = AREA_FALLBACK_RE.search(combined)

        records.append(
            {
                "data_source": "Web_Listing",
                "source_portal": target["name"],
                "raw_title": raw_title,
                "raw_price": raw_price,
                "raw_location": raw_location,
                "raw_property_type": _infer_property_type(combined, default=target["default_property_type"]),
                "raw_bedrooms": m_bed.group(1) if m_bed else None,
                "raw_area_sqm": f"{m_area.group(1)} sqm" if m_area else None,
                "raw_furnishing": _extract_furnishing_hint(combined),
                "raw_listing_date": run_date,
                "raw_amenities": strip_pii(combined[:280]),
                "raw_extra_contact": None,
                "image_url": img_el.get("src") if img_el and img_el.get("src") else None,
            }
        )
    return records


def _parse_realestate_kh(soup: BeautifulSoup, target: Dict[str, str], run_date: str) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for card in soup.select("article.s3-rcard"):
        title_el = card.select_one("h2.s3-hl")
        price_el = card.select_one("span.s3-pr")
        loc_el = card.select_one("span.s3-ad")
        meta_items = [m.get_text(" ", strip=True) for m in card.select("span.s3-mi")]
        img_el = card.select_one("img.s3-cur, img")

        raw_title = strip_pii(title_el.get_text(" ", strip=True)) if title_el else None
        raw_price = price_el.get_text(" ", strip=True) if price_el else None
        raw_location = strip_pii(loc_el.get_text(" ", strip=True)) if loc_el else None
        meta_text = " ".join(meta_items)

        if (not raw_title and not raw_price) or is_sale_only_listing(raw_title):
            continue

        combined = f"{raw_title or ''} {meta_text}"
        m_bed = BED_FALLBACK_RE.search(combined)
        m_area = AREA_FALLBACK_RE.search(combined)

        records.append(
            {
                "data_source": "Web_Listing",
                "source_portal": target["name"],
                "raw_title": raw_title,
                "raw_price": raw_price,
                "raw_location": raw_location,
                "raw_property_type": _infer_property_type(combined, default=target["default_property_type"]),
                "raw_bedrooms": m_bed.group(1) if m_bed else None,
                "raw_area_sqm": f"{m_area.group(1)} sqm" if m_area else None,
                "raw_furnishing": _extract_furnishing_hint(combined),
                "raw_listing_date": run_date,
                "raw_amenities": strip_pii(combined[:280]),
                "raw_extra_contact": None,
                "image_url": img_el.get("src") if img_el and img_el.get("src") else None,
            }
        )
    return records


def _parse_ips_cambodia(soup: BeautifulSoup, target: Dict[str, str], run_date: str) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for card in soup.select("article.ips-property-card"):
        rent_link = card.select_one('a[href*="/rent/"]')
        if not rent_link:
            continue

        title_el = card.select_one("a.no-underline")
        price_el = card.select_one("div.price")
        loc_el = card.select_one("p.ips-property-card-location")
        meta_spans = [s.get_text(" ", strip=True) for s in card.select("span.opacity-70")]
        img_el = card.select_one("img")

        raw_title = strip_pii(title_el.get_text(" ", strip=True)) if title_el else None
        if raw_title and "for sale" in raw_title.lower():
            continue

        raw_price = price_el.get_text(" ", strip=True) if price_el else None
        raw_location = strip_pii(loc_el.get_text(" ", strip=True)) if loc_el else None
        meta_text = " ".join(meta_spans)
        combined = f"{raw_title or ''} {meta_text}"

        m_bed = BED_FALLBACK_RE.search(combined)
        m_area = AREA_FALLBACK_RE.search(combined)

        records.append(
            {
                "data_source": "Web_Listing",
                "source_portal": target["name"],
                "raw_title": raw_title,
                "raw_price": raw_price,
                "raw_location": raw_location,
                "raw_property_type": _infer_property_type(combined, default=target["default_property_type"]),
                "raw_bedrooms": m_bed.group(1) if m_bed else None,
                "raw_area_sqm": f"{m_area.group(1)} sqm" if m_area else None,
                "raw_furnishing": _extract_furnishing_hint(combined),
                "raw_listing_date": run_date,
                "raw_amenities": strip_pii(combined[:280]),
                "raw_extra_contact": None,
                "image_url": img_el.get("src") if img_el and img_el.get("src") else None,
            }
        )
    return records


PARSER_REGISTRY = {
    "khmer24": _parse_khmer24,
    "realestate_kh": _parse_realestate_kh,
    "ips_cambodia": _parse_ips_cambodia,
}


def scrape_single_portal(
    portal: Dict[str, str],
    max_pages: int = SCRAPE_MAX_PAGES,
    delay_seconds: float = SCRAPE_DELAY_SECONDS,
    batch_date: str | None = None,
    session: requests.Session | None = None,
) -> List[Dict[str, object]]:
    """Politely scrape public rental listings from one configured Cambodian portal target."""
    records: List[Dict[str, object]] = []
    run_date = batch_date or date.today().isoformat()
    first_url = portal["url_template"].format(page=1)

    owns_session = session is None
    active_session = session or _build_http_session(USER_AGENT)
    try:
        if not is_scraping_allowed(first_url, session=active_session):
            logger.info("robots.txt disallows scraping %s (%s); skipping.", portal["name"], first_url)
            return records

        parse_fn = PARSER_REGISTRY[portal["parser"]]
        headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}

        for page in range(1, max_pages + 1):
            url = portal["url_template"].format(page=page)
            try:
                response = active_session.get(url, headers=headers, timeout=(5, 15))
                if response.status_code != 200:
                    logger.warning("%s page %s returned HTTP %s", portal["name"], page, response.status_code)
                    break

                soup = BeautifulSoup(response.text, "lxml")
                page_records = parse_fn(soup, portal, run_date)
                if not page_records:
                    logger.info("%s page %s returned 0 rental cards; stopping pagination.", portal["name"], page)
                    break

                records.extend(page_records)
                logger.info("Scraped %d listings from %s (page %d)", len(page_records), portal["name"], page)
            except requests.RequestException as exc:
                logger.warning("Request error on %s page %s: %s", portal["name"], page, exc)
                break

            if page < max_pages:
                time.sleep(delay_seconds)
    finally:
        if owns_session:
            active_session.close()

    return records


def extract_web_listings(
    batch_date: str | None = None,
    mode: str | None = None,
    max_pages: int = SCRAPE_MAX_PAGES,
) -> Path:
    """Extract secondary Phnom Penh web listings strictly from live portals and save to data/raw/YYYY-MM-DD/web_listings.csv."""
    selected_mode = (mode or SCRAPE_MODE or "live").lower()
    if selected_mode != "live":
        raise ValueError(
            f"Only 'live' secondary scraping is allowed in production ETL (got mode={selected_mode!r})."
        )

    run_date = batch_date or date.today().isoformat()
    out_dir = get_batch_dir(run_date)
    out_path = out_dir / "web_listings.csv"
    clear_robots_cache()

    records: List[Dict[str, object]] = []
    with _build_http_session(USER_AGENT) as session:
        for portal in PORTAL_TARGETS:
            records.extend(
                scrape_single_portal(portal, max_pages=max_pages, batch_date=run_date, session=session)
            )
            time.sleep(SCRAPE_DELAY_SECONDS)

    if not records:
        raise RuntimeError(
            "Live scraping returned 0 rows across all portals. Check internet connectivity or portal availability."
        )

    df = pd.DataFrame(records)
    df.to_csv(out_path, index=False)
    logger.info("Saved live raw web listings snapshot -> %s (%d rows)", out_path, len(df))
    return out_path


def validate_raw_extract(csv_path: str | Path) -> Dict[str, object]:
    """Validate that the raw scraped CSV exists, is non-empty, and has required columns."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Raw extract file does not exist: {path}")

    df = pd.read_csv(path, dtype=str)
    if df.empty:
        raise ValueError(f"Raw extract file is empty: {path}")

    missing_cols = sorted(REQUIRED_RAW_COLUMNS - set(df.columns))
    if missing_cols:
        raise ValueError(f"Raw extract missing required columns {missing_cols}: {path}")

    summary = {
        "csv_path": str(path),
        "total_rows": int(len(df)),
        "portals": df["source_portal"].value_counts().to_dict(),
    }
    logger.info("Validated raw extract: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = extract_web_listings(mode="live")
    print(validate_raw_extract(path))
