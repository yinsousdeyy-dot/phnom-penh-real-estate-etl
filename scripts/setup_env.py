"""Generate or refresh local .env credentials and Airflow cryptographic secrets.

Usage:
    python scripts/setup_env.py                # Fill missing/placeholder secrets, enforce SCRAPE_MODE=live
    python scripts/setup_env.py --regenerate   # Rotate all local passwords and Airflow keys
"""

from __future__ import annotations

import argparse
import re
import secrets
from pathlib import Path
from typing import Dict

from cryptography.fernet import Fernet

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

PLACEHOLDER_PREFIXES = ("change_me", "your_", "replace_")


def generate_fernet_key() -> str:
    """Return a valid URL-safe base64 32-byte Fernet key for Apache Airflow."""
    return Fernet.generate_key().decode("ascii")


def generate_secret_key(n_bytes: int = 32) -> str:
    """Return a hex secret key for Airflow webserver session signing."""
    return secrets.token_hex(n_bytes)


def generate_safe_password(length: int = 20) -> str:
    """Generate a strong URL-safe alphanumeric password (safe inside SQLAlchemy URIs)."""
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _is_missing_or_placeholder(value: str | None) -> bool:
    if value is None or not value.strip():
        return True
    low = value.strip().lower()
    return any(low.startswith(prefix) for prefix in PLACEHOLDER_PREFIXES)


def parse_env_file(path: Path) -> Dict[str, str]:
    """Parse KEY=VALUE pairs from an existing .env file."""
    data: Dict[str, str] = {}
    if not path.exists():
        return data
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def build_env_values(existing: Dict[str, str], regenerate: bool = False) -> Dict[str, str]:
    """Build complete .env key/value configuration with strict SCRAPE_MODE=live."""
    values: Dict[str, str] = {
        "POSTGRES_USER": existing.get("POSTGRES_USER") or "etl_admin",
        "POSTGRES_PASSWORD": existing.get("POSTGRES_PASSWORD", ""),
        "POSTGRES_DB": existing.get("POSTGRES_DB") or "phnom_penh_realestate",
        "POSTGRES_HOST": existing.get("POSTGRES_HOST") or "localhost",
        "POSTGRES_PORT": existing.get("POSTGRES_PORT") or "5432",
        "ETL_WRITER_USER": existing.get("ETL_WRITER_USER") or "etl_writer",
        "ETL_WRITER_PASSWORD": existing.get("ETL_WRITER_PASSWORD", ""),
        "VIZ_READER_USER": existing.get("VIZ_READER_USER") or "viz_reader",
        "VIZ_READER_PASSWORD": existing.get("VIZ_READER_PASSWORD", ""),
        "AIRFLOW_DB_NAME": existing.get("AIRFLOW_DB_NAME") or "airflow_meta",
        "AIRFLOW_UID": existing.get("AIRFLOW_UID") or "50000",
        "AIRFLOW_ADMIN_USER": existing.get("AIRFLOW_ADMIN_USER") or "admin",
        "AIRFLOW_ADMIN_PASSWORD": existing.get("AIRFLOW_ADMIN_PASSWORD", ""),
        "AIRFLOW_ADMIN_EMAIL": existing.get("AIRFLOW_ADMIN_EMAIL") or "admin@cadt.edu.kh",
        "AIRFLOW__CORE__FERNET_KEY": existing.get("AIRFLOW__CORE__FERNET_KEY", ""),
        "AIRFLOW__WEBSERVER__SECRET_KEY": existing.get("AIRFLOW__WEBSERVER__SECRET_KEY", ""),
        "AIRFLOW_EMAIL_ON_FAILURE": existing.get("AIRFLOW_EMAIL_ON_FAILURE") or "false",
        "ALERT_WEBHOOK_URL": existing.get("ALERT_WEBHOOK_URL", ""),
        "KHR_TO_USD_RATE": existing.get("KHR_TO_USD_RATE") or "4050.0",
        "SCRAPE_MODE": "live",
        "SCRAPE_MAX_PAGES": existing.get("SCRAPE_MAX_PAGES") or "3",
        "SCRAPE_DELAY_SECONDS": existing.get("SCRAPE_DELAY_SECONDS") or "2.0",
        "STREAMLIT_SERVER_PORT": existing.get("STREAMLIT_SERVER_PORT") or "8501",
        "DATA_SOURCE_PREFERENCE": existing.get("DATA_SOURCE_PREFERENCE") or "auto",
        "ENABLE_HADOOP_HIVE": existing.get("ENABLE_HADOOP_HIVE") or "false",
        "UBUNTU_SERVER_HOST": existing.get("UBUNTU_SERVER_HOST") or "localhost",
        "UBUNTU_SSH_PORT": existing.get("UBUNTU_SSH_PORT") or "22",
        "UBUNTU_SSH_USER": existing.get("UBUNTU_SSH_USER") or "ubuntu",
        "HDFS_NAMENODE_HOST": existing.get("HDFS_NAMENODE_HOST") or "localhost",
        "HDFS_IPC_PORT": existing.get("HDFS_IPC_PORT") or "9000",
        "HDFS_WEBHDFS_PORT": existing.get("HDFS_WEBHDFS_PORT") or "9870",
        "HDFS_USER": existing.get("HDFS_USER") or "hadoop",
        "HDFS_BASE_DIR": existing.get("HDFS_BASE_DIR") or "/phnom_penh",
        "HDFS_MODE": existing.get("HDFS_MODE") or "auto",
        "YARN_RM_HOST": existing.get("YARN_RM_HOST") or "localhost",
        "YARN_RM_PORT": existing.get("YARN_RM_PORT") or "8088",
        "HADOOP_HOME": existing.get("HADOOP_HOME") or "/opt/hadoop",
        "HIVE_HOST": existing.get("HIVE_HOST") or "localhost",
        "HIVE_PORT": existing.get("HIVE_PORT") or "10000",
        "HIVE_DATABASE": existing.get("HIVE_DATABASE") or "phnom_penh_lake",
        "HIVE_USER": existing.get("HIVE_USER") or "hadoop",
        "HIVE_MODE": existing.get("HIVE_MODE") or "auto",
    }

    for pw_key in (
        "POSTGRES_PASSWORD",
        "ETL_WRITER_PASSWORD",
        "VIZ_READER_PASSWORD",
        "AIRFLOW_ADMIN_PASSWORD",
    ):
        if regenerate or _is_missing_or_placeholder(values[pw_key]):
            values[pw_key] = generate_safe_password()

    if regenerate or _is_missing_or_placeholder(values["AIRFLOW__CORE__FERNET_KEY"]):
        values["AIRFLOW__CORE__FERNET_KEY"] = generate_fernet_key()

    if regenerate or _is_missing_or_placeholder(values["AIRFLOW__WEBSERVER__SECRET_KEY"]):
        values["AIRFLOW__WEBSERVER__SECRET_KEY"] = generate_secret_key()

    # Keep sanitize check for URI-safe passwords
    values["POSTGRES_PASSWORD"] = re.sub(r"[^A-Za-z0-9_.-]", "", values["POSTGRES_PASSWORD"])
    return values


def render_env_text(values: Dict[str, str]) -> str:
    """Render structured, well-documented .env content."""
    return "\n".join(
        [
            "# ============================================================================",
            "# Phnom Penh Real Estate ETL & Visualization — Environment Configuration",
            "# Generated/verified by: python scripts/setup_env.py",
            "# NOTE: Zero external/paid API keys are needed (scraping uses public HTML).",
            "# ============================================================================",
            "",
            "# --- 1. PostgreSQL Data Warehouse Credentials (Self-Defined Local DB) ---",
            f"POSTGRES_USER={values['POSTGRES_USER']}",
            f"POSTGRES_PASSWORD={values['POSTGRES_PASSWORD']}",
            f"POSTGRES_DB={values['POSTGRES_DB']}",
            f"POSTGRES_HOST={values['POSTGRES_HOST']}",
            f"POSTGRES_PORT={values['POSTGRES_PORT']}",
            "",
            "# --- 2. Role-Based Access Control (RBAC) Credentials ---",
            f"ETL_WRITER_USER={values['ETL_WRITER_USER']}",
            f"ETL_WRITER_PASSWORD={values['ETL_WRITER_PASSWORD']}",
            f"VIZ_READER_USER={values['VIZ_READER_USER']}",
            f"VIZ_READER_PASSWORD={values['VIZ_READER_PASSWORD']}",
            "",
            "# --- 3. Apache Airflow Credentials & Self-Generated Cryptographic Secrets ---",
            f"AIRFLOW_DB_NAME={values['AIRFLOW_DB_NAME']}",
            f"AIRFLOW_UID={values['AIRFLOW_UID']}",
            f"AIRFLOW_ADMIN_USER={values['AIRFLOW_ADMIN_USER']}",
            f"AIRFLOW_ADMIN_PASSWORD={values['AIRFLOW_ADMIN_PASSWORD']}",
            f"AIRFLOW_ADMIN_EMAIL={values['AIRFLOW_ADMIN_EMAIL']}",
            f"AIRFLOW__CORE__FERNET_KEY={values['AIRFLOW__CORE__FERNET_KEY']}",
            f"AIRFLOW__WEBSERVER__SECRET_KEY={values['AIRFLOW__WEBSERVER__SECRET_KEY']}",
            f"AIRFLOW_EMAIL_ON_FAILURE={values['AIRFLOW_EMAIL_ON_FAILURE']}",
            f"ALERT_WEBHOOK_URL={values['ALERT_WEBHOOK_URL']}",
            "",
            "# --- 4. ETL Pipeline & Live Web Scraping Configuration ---",
            f"KHR_TO_USD_RATE={values['KHR_TO_USD_RATE']}",
            f"SCRAPE_MODE={values['SCRAPE_MODE']}",
            f"SCRAPE_MAX_PAGES={values['SCRAPE_MAX_PAGES']}",
            f"SCRAPE_DELAY_SECONDS={values['SCRAPE_DELAY_SECONDS']}",
            "",
            "# --- 5. Streamlit & Power BI Serving Configuration ---",
            f"STREAMLIT_SERVER_PORT={values['STREAMLIT_SERVER_PORT']}",
            f"DATA_SOURCE_PREFERENCE={values['DATA_SOURCE_PREFERENCE']}",
            "",
            "# --- 6. Ubuntu Server, Hadoop (HDFS + YARN) & Apache Hive Data Lake ---",
            f"ENABLE_HADOOP_HIVE={values['ENABLE_HADOOP_HIVE']}",
            f"UBUNTU_SERVER_HOST={values['UBUNTU_SERVER_HOST']}",
            f"UBUNTU_SSH_PORT={values['UBUNTU_SSH_PORT']}",
            f"UBUNTU_SSH_USER={values['UBUNTU_SSH_USER']}",
            f"HDFS_NAMENODE_HOST={values['HDFS_NAMENODE_HOST']}",
            f"HDFS_IPC_PORT={values['HDFS_IPC_PORT']}",
            f"HDFS_WEBHDFS_PORT={values['HDFS_WEBHDFS_PORT']}",
            f"HDFS_USER={values['HDFS_USER']}",
            f"HDFS_BASE_DIR={values['HDFS_BASE_DIR']}",
            f"HDFS_MODE={values['HDFS_MODE']}",
            f"YARN_RM_HOST={values['YARN_RM_HOST']}",
            f"YARN_RM_PORT={values['YARN_RM_PORT']}",
            f"HADOOP_HOME={values['HADOOP_HOME']}",
            f"HIVE_HOST={values['HIVE_HOST']}",
            f"HIVE_PORT={values['HIVE_PORT']}",
            f"HIVE_DATABASE={values['HIVE_DATABASE']}",
            f"HIVE_USER={values['HIVE_USER']}",
            f"HIVE_MODE={values['HIVE_MODE']}",
            "",
        ]
    )


def ensure_env_file(env_path: Path = ENV_PATH, regenerate: bool = False) -> Dict[str, str]:
    """Create or update .env with real cryptographic keys and SCRAPE_MODE=live."""
    existing = parse_env_file(env_path)
    values = build_env_values(existing, regenerate=regenerate)
    env_path.write_text(render_env_text(values), encoding="utf-8")
    return values


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate local credentials and secrets in .env.")
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="Rotate all local passwords, Fernet key, and Airflow webserver secret key.",
    )
    args = parser.parse_args()
    values = ensure_env_file(regenerate=args.regenerate)
    print(f"Updated {ENV_PATH} (SCRAPE_MODE={values['SCRAPE_MODE']}, Fernet key len={len(values['AIRFLOW__CORE__FERNET_KEY'])})")


if __name__ == "__main__":
    main()
