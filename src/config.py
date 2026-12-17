"""Centralized configuration, constants, and database helpers for the ETL pipeline."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Dict
from urllib.parse import quote_plus

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DATA_POWERBI_DIR = PROJECT_ROOT / "data" / "powerbi"
SQL_DIR = PROJECT_ROOT / "sql"

# Operational exchange rate defined in the technical report (4,050 KHR = 1.00 USD)
KHR_TO_USD_RATE: float = float(os.getenv("KHR_TO_USD_RATE", "4050.0"))

# Scraping defaults (strict secondary live portal scraping)
SCRAPE_MODE: str = os.getenv("SCRAPE_MODE", "live").lower()
SCRAPE_MAX_PAGES: int = int(os.getenv("SCRAPE_MAX_PAGES", "3"))
SCRAPE_DELAY_SECONDS: float = float(os.getenv("SCRAPE_DELAY_SECONDS", "2.0"))
USER_AGENT: str = (
    "CADT-DS-G2-AcademicResearchBot/1.0 "
    "(Cambodia Academy of Digital Technology; Data Engineering Course)"
)

# Ubuntu Server, Hadoop (HDFS + YARN), and Apache Hive Data Lake configuration
ENABLE_HADOOP_HIVE: bool = os.getenv("ENABLE_HADOOP_HIVE", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
UBUNTU_SERVER_HOST: str = os.getenv("UBUNTU_SERVER_HOST", "localhost")
UBUNTU_SSH_PORT: int = int(os.getenv("UBUNTU_SSH_PORT", "22"))
UBUNTU_SSH_USER: str = os.getenv("UBUNTU_SSH_USER", "ubuntu")

HDFS_NAMENODE_HOST: str = os.getenv("HDFS_NAMENODE_HOST", UBUNTU_SERVER_HOST)
HDFS_IPC_PORT: int = int(os.getenv("HDFS_IPC_PORT", "9000"))
HDFS_WEBHDFS_PORT: int = int(os.getenv("HDFS_WEBHDFS_PORT", "9870"))
HDFS_USER: str = os.getenv("HDFS_USER", "hadoop")
HDFS_BASE_DIR: str = os.getenv("HDFS_BASE_DIR", "/phnom_penh").rstrip("/")
HDFS_MODE: str = os.getenv("HDFS_MODE", "auto").strip().lower()  # auto | webhdfs | cli

YARN_RM_HOST: str = os.getenv("YARN_RM_HOST", HDFS_NAMENODE_HOST)
YARN_RM_PORT: int = int(os.getenv("YARN_RM_PORT", "8088"))
HADOOP_HOME: str = os.getenv("HADOOP_HOME", "/opt/hadoop")

HIVE_HOST: str = os.getenv("HIVE_HOST", HDFS_NAMENODE_HOST)
HIVE_PORT: int = int(os.getenv("HIVE_PORT", "10000"))
HIVE_DATABASE: str = os.getenv("HIVE_DATABASE", "phnom_penh_lake")
HIVE_USER: str = os.getenv("HIVE_USER", HDFS_USER)
HIVE_PASSWORD: str = os.getenv("HIVE_PASSWORD", "")
HIVE_MODE: str = os.getenv("HIVE_MODE", "auto").strip().lower()  # auto | pyhive | beeline

# Official 14 Administrative Khans of Phnom Penh:
# urban_zone, distance_to_cadt_km, WGS84 centroid lat/lon, and market benchmark median rent (USD)
OFFICIAL_14_KHANS: Dict[str, Dict[str, object]] = {
    "Chamkar Mon": {
        "urban_zone": "Inner City",
        "distance_to_cadt_km": 12.50,
        "latitude": 11.5449,
        "longitude": 104.9256,
        "benchmark_median_usd": 750.0,
    },
    "Daun Penh": {
        "urban_zone": "Inner City",
        "distance_to_cadt_km": 9.50,
        "latitude": 11.5730,
        "longitude": 104.9230,
        "benchmark_median_usd": 700.0,
    },
    "Prampir Makara": {
        "urban_zone": "Inner City",
        "distance_to_cadt_km": 10.50,
        "latitude": 11.5625,
        "longitude": 104.9120,
        "benchmark_median_usd": 550.0,
    },
    "Tuol Kouk": {
        "urban_zone": "Inner City",
        "distance_to_cadt_km": 10.00,
        "latitude": 11.5761,
        "longitude": 104.8965,
        "benchmark_median_usd": 550.0,
    },
    "Dangkao": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 21.00,
        "latitude": 11.4922,
        "longitude": 104.8825,
        "benchmark_median_usd": 280.0,
    },
    "Mean Chey": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 16.50,
        "latitude": 11.5222,
        "longitude": 104.9080,
        "benchmark_median_usd": 380.0,
    },
    "Russey Keo": {
        "urban_zone": "Northern Hub",
        "distance_to_cadt_km": 5.50,
        "latitude": 11.6195,
        "longitude": 104.9042,
        "benchmark_median_usd": 320.0,
    },
    "Sen Sok": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 12.00,
        "latitude": 11.5912,
        "longitude": 104.8681,
        "benchmark_median_usd": 420.0,
    },
    "Pou Senchey": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 19.50,
        "latitude": 11.5564,
        "longitude": 104.8239,
        "benchmark_median_usd": 260.0,
    },
    "Chroy Changvar": {
        "urban_zone": "Campus Zone",
        "distance_to_cadt_km": 2.50,
        "latitude": 11.6167,
        "longitude": 104.9350,
        "benchmark_median_usd": 380.0,
    },
    "Prek Pnov": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 11.00,
        "latitude": 11.6625,
        "longitude": 104.8550,
        "benchmark_median_usd": 240.0,
    },
    "Chbar Ampov": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 16.00,
        "latitude": 11.5284,
        "longitude": 104.9567,
        "benchmark_median_usd": 500.0,
    },
    "Boeng Keng Kang": {
        "urban_zone": "Inner City",
        "distance_to_cadt_km": 12.00,
        "latitude": 11.5504,
        "longitude": 104.9232,
        "benchmark_median_usd": 850.0,
    },
    "Kamboul": {
        "urban_zone": "Outer Suburb",
        "distance_to_cadt_km": 25.00,
        "latitude": 11.5260,
        "longitude": 104.7690,
        "benchmark_median_usd": 220.0,
    },
}

# Mapping common abbreviations, misspellings, and sangkat references to official 14 Khans
KHAN_ALIASES: Dict[str, str] = {
    "chamkar mon": "Chamkar Mon",
    "chamkarmon": "Chamkar Mon",
    "chamkar morn": "Chamkar Mon",
    "tonle bassac": "Chamkar Mon",
    "ttp": "Chamkar Mon",
    "tuol tompoung": "Chamkar Mon",
    "toul tompong": "Chamkar Mon",
    "russian market": "Chamkar Mon",
    "daun penh": "Daun Penh",
    "doun penh": "Daun Penh",
    "riverside": "Daun Penh",
    "wat phnom": "Daun Penh",
    "prampir makara": "Prampir Makara",
    "prampir meakkakra": "Prampir Makara",
    "7 makara": "Prampir Makara",
    "7m": "Prampir Makara",
    "seven makara": "Prampir Makara",
    "tuol kouk": "Tuol Kouk",
    "toul kouk": "Tuol Kouk",
    "toul kork": "Tuol Kouk",
    "tuol kork": "Tuol Kouk",
    "toulkork": "Tuol Kouk",
    "tk": "Tuol Kouk",
    "dangkao": "Dangkao",
    "dangkor": "Dangkao",
    "mean chey": "Mean Chey",
    "meanchey": "Mean Chey",
    "stung meanchey": "Mean Chey",
    "russey keo": "Russey Keo",
    "russei keo": "Russey Keo",
    "russi keo": "Russey Keo",
    "ruessey keo": "Russey Keo",
    "ruessei kaev": "Russey Keo",
    "russei kaev": "Russey Keo",
    "rk": "Russey Keo",
    "sen sok": "Sen Sok",
    "sensok": "Sen Sok",
    "saensokh": "Sen Sok",
    "saen sokh": "Sen Sok",
    "phnom penh thmey": "Sen Sok",
    "pou senchey": "Pou Senchey",
    "por senchey": "Pou Senchey",
    "porsenchey": "Pou Senchey",
    "pur senchey": "Pou Senchey",
    "chroy changvar": "Chroy Changvar",
    "chroy changva": "Chroy Changvar",
    "chrouy changvar": "Chroy Changvar",
    "chrouy changva": "Chroy Changvar",
    "prek leap": "Chroy Changvar",
    "prek leab": "Chroy Changvar",
    "cadt": "Chroy Changvar",
    "prek pnov": "Prek Pnov",
    "prek phnov": "Prek Pnov",
    "preaek pnov": "Prek Pnov",
    "chbar ampov": "Chbar Ampov",
    "chba ampov": "Chbar Ampov",
    "boeng keng kang": "Boeng Keng Kang",
    "boeung keng kang": "Boeng Keng Kang",
    "bkk": "Boeng Keng Kang",
    "bkk1": "Boeng Keng Kang",
    "bkk 1": "Boeng Keng Kang",
    "bkk2": "Boeng Keng Kang",
    "bkk 2": "Boeng Keng Kang",
    "bkk3": "Boeng Keng Kang",
    "bkk 3": "Boeng Keng Kang",
    "kamboul": "Kamboul",
    "kambol": "Kamboul",
}

CANONICAL_COLUMNS = [
    "data_source",
    "source_name",
    "source_type",
    "district_khan",
    "property_type",
    "monthly_rent_usd",
    "area_sqm",
    "bedrooms",
    "furnishing_status",
    "listing_date",
    "listing_title",
    "image_url",
    "amenities_text",
    "commute_minutes",
    "satisfaction_rating",
]


def get_batch_dir(batch_date: str | None = None, base_dir: Path = DATA_RAW_DIR) -> Path:
    """Return (and create) the dated directory for a batch run (YYYY-MM-DD)."""
    run_date = batch_date or date.today().isoformat()
    target = base_dir / run_date
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_database_url(role: str = "admin") -> str:
    """Build URL-encoded SQLAlchemy PostgreSQL connection URL from environment variables."""
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "phnom_penh_realestate")

    if role == "etl":
        user = os.getenv("ETL_WRITER_USER", "etl_writer")
        password = os.getenv("ETL_WRITER_PASSWORD", "change_me_etl_password")
    elif role == "viz":
        user = os.getenv("VIZ_READER_USER", "viz_reader")
        password = os.getenv("VIZ_READER_PASSWORD", "change_me_viz_password")
    else:
        user = os.getenv("POSTGRES_USER", "etl_admin")
        password = os.getenv("POSTGRES_PASSWORD", "change_me_strong_password")

    return f"postgresql+psycopg2://{quote_plus(user)}:{quote_plus(password)}@{host}:{port}/{quote_plus(db)}"


def create_db_engine(
    role: str = "admin",
    connect_timeout: int = 5,
    url: str | None = None,
):
    """Create a SQLAlchemy Engine with pre-ping health checks and explicit connect timeout."""
    from sqlalchemy import create_engine

    db_url = url or get_database_url(role=role)
    return create_engine(
        db_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": connect_timeout},
    )
