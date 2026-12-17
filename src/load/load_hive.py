"""Apache Hive Data Lake initializer and partition registrar over Hadoop HDFS.

Connects to HiveServer2 (:10000) on Ubuntu Server using whichever client is available:
  - 'pyhive'  : Python Thrift client (`pyhive.hive` or `impala.dbapi`), ideal for remote/Docker runs
  - 'beeline' : Native Hive CLI (`beeline -u jdbc:hive2://...`), ideal directly on Ubuntu Server
"""

from __future__ import annotations

import logging
import shutil
import socket
import subprocess
from datetime import date
from pathlib import Path
from typing import Dict, List

from src.config import (
    HDFS_BASE_DIR,
    HIVE_DATABASE,
    HIVE_HOST,
    HIVE_MODE,
    HIVE_PASSWORD,
    HIVE_PORT,
    HIVE_USER,
    SQL_DIR,
)
from src.load.hdfs_client import build_hdfs_paths

logger = logging.getLogger(__name__)


def build_hive_jdbc_url(
    host: str = HIVE_HOST,
    port: int = HIVE_PORT,
    database: str = "default",
) -> str:
    """Build standard HiveServer2 JDBC URI."""
    return f"jdbc:hive2://{host}:{port}/{database}"


DEFAULT_HIVE_DATABASE = "phnom_penh_lake"
DEFAULT_HDFS_BASE_DIR = "/phnom_penh"


def render_hive_ddl(
    hql_text: str,
    database: str = HIVE_DATABASE,
    base_dir: str = HDFS_BASE_DIR,
) -> str:
    """Substitute configured HIVE_DATABASE and HDFS_BASE_DIR into 05_hive_datalake.hql."""
    rendered = hql_text
    clean_base = "/" + base_dir.strip("/")
    if database and database != DEFAULT_HIVE_DATABASE:
        rendered = rendered.replace(DEFAULT_HIVE_DATABASE, database)
    if clean_base != DEFAULT_HDFS_BASE_DIR:
        rendered = rendered.replace(f"'{DEFAULT_HDFS_BASE_DIR}/", f"'{clean_base}/")
    return rendered


def split_hql_statements(hql_text: str) -> List[str]:
    """Strip `--` line comments and split HiveQL script into executable statements."""
    cleaned_lines = []
    for line in hql_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        cleaned_lines.append(line)
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def build_add_partition_statements(
    batch_date: str | None = None,
    base_dir: str = HDFS_BASE_DIR,
    database: str = HIVE_DATABASE,
    include_gold: bool = True,
) -> List[str]:
    """Build idempotent ALTER TABLE ADD PARTITION HiveQL statements for a batch date."""
    run_date = batch_date or date.today().isoformat()
    paths = build_hdfs_paths(run_date, base_dir=base_dir)
    stmts = [
        f"ALTER TABLE {database}.bronze_web_listings "
        f"ADD IF NOT EXISTS PARTITION (dt='{run_date}') "
        f"LOCATION '{paths['bronze_web_dir']}'",
        f"ALTER TABLE {database}.silver_rental_listings "
        f"ADD IF NOT EXISTS PARTITION (dt='{run_date}') "
        f"LOCATION '{paths['silver_dir']}'",
    ]
    if include_gold:
        stmts.append(
            f"ALTER TABLE {database}.gold_yarn_district_summary "
            f"ADD IF NOT EXISTS PARTITION (dt='{run_date}') "
            f"LOCATION '{paths['gold_yarn_dir']}'"
        )
    return stmts


def resolve_hive_mode(mode: str | None = None) -> str:
    """Choose 'beeline' or 'pyhive' based on configured mode and installed client."""
    selected = (mode or HIVE_MODE or "auto").lower()
    if selected in {"beeline", "pyhive"}:
        return selected
    try:
        import pyhive.hive  # noqa: F401

        return "pyhive"
    except ImportError:
        pass
    try:
        import impala.dbapi  # noqa: F401

        return "pyhive"
    except ImportError:
        pass
    if shutil.which("beeline"):
        return "beeline"
    return "beeline"


def _execute_via_pyhive(statements: List[str], host: str, port: int, user: str, password: str) -> None:
    conn = None
    try:
        try:
            from pyhive import hive as pyhive_mod

            conn = pyhive_mod.Connection(host=host, port=port, username=user, auth="NONE")
        except ImportError:
            from impala.dbapi import connect as impala_connect

            conn = impala_connect(
                host=host,
                port=port,
                user=user,
                password=password or None,
                auth_mechanism="PLAIN" if password else "NOSASL",
            )

        cursor = conn.cursor()
        for stmt in statements:
            logger.info("Executing HiveQL (Thrift): %s...", stmt.splitlines()[0][:90])
            cursor.execute(stmt)
        cursor.close()
    finally:
        if conn is not None:
            conn.close()


def _execute_via_beeline(statements: List[str], host: str, port: int, user: str) -> None:
    beeline_bin = shutil.which("beeline")
    if not beeline_bin:
        raise FileNotFoundError(
            "Neither `pyhive`/`impyla` nor `beeline` CLI is installed. "
            "Install `pip install pyhive thrift` (or run on Ubuntu Server with Hive beeline)."
        )
    jdbc_url = build_hive_jdbc_url(host=host, port=port, database="default")
    script = ";\n".join(statements) + ";"
    cmd = [beeline_bin, "-u", jdbc_url, "-n", user, "--silent=true", "-e", script]
    logger.info("Executing %d HiveQL statements via beeline (%s)", len(statements), jdbc_url)
    subprocess.run(cmd, check=True)


def execute_hive_statements(
    statements: List[str],
    mode: str | None = None,
    host: str = HIVE_HOST,
    port: int = HIVE_PORT,
    user: str = HIVE_USER,
    password: str = HIVE_PASSWORD,
) -> str:
    """Execute a list of HiveQL statements using the resolved transport."""
    active_mode = resolve_hive_mode(mode)
    if active_mode == "pyhive":
        _execute_via_pyhive(statements, host=host, port=port, user=user, password=password)
    else:
        _execute_via_beeline(statements, host=host, port=port, user=user)
    return active_mode


def check_hive_health(host: str = HIVE_HOST, port: int = HIVE_PORT, timeout: float = 5.0) -> Dict[str, object]:
    """Check TCP connectivity to HiveServer2 (`:10000`)."""
    with socket.create_connection((host, port), timeout=timeout):
        return {"status": "UP", "endpoint": build_hive_jdbc_url(host, port, HIVE_DATABASE)}


def register_hive_datalake(
    batch_date: str | None = None,
    include_gold: bool = True,
    hql_path: Path | None = None,
    mode: str | None = None,
) -> Dict[str, object]:
    """Initialize Hive Bronze/Silver/Gold external tables and register batch partitions."""
    run_date = batch_date or date.today().isoformat()
    ddl_file = hql_path or (SQL_DIR / "05_hive_datalake.hql")
    ddl_text = render_hive_ddl(ddl_file.read_text(encoding="utf-8"))
    ddl_stmts = split_hql_statements(ddl_text)
    part_stmts = build_add_partition_statements(batch_date=run_date, include_gold=include_gold)
    all_stmts = ddl_stmts + part_stmts

    used_mode = execute_hive_statements(all_stmts, mode=mode)
    summary = {
        "status": "REGISTERED",
        "batch_date": run_date,
        "database": HIVE_DATABASE,
        "statements_executed": len(all_stmts),
        "mode": used_mode,
    }
    logger.info("Apache Hive Data Lake registration complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print("Hive Health:", check_hive_health())
    print(register_hive_datalake())
