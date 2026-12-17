"""Connectivity verifier for Ubuntu Server, Hadoop HDFS, YARN, Apache Hive, Airflow & PostgreSQL.

Usage:
    python scripts/test_ubuntu_connections.py
    python scripts/test_ubuntu_connections.py --host 192.168.1.50
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import (
    HDFS_NAMENODE_HOST,
    HDFS_USER,
    HDFS_WEBHDFS_PORT,
    HIVE_HOST,
    HIVE_PORT,
    UBUNTU_SERVER_HOST,
    UBUNTU_SSH_PORT,
    YARN_RM_HOST,
    YARN_RM_PORT,
)
from src.load.hdfs_client import check_hdfs_health, check_yarn_health
from src.load.load_hive import check_hive_health


def _check_tcp(host: str, port: int, timeout: float = 3.0) -> Dict[str, object]:
    with socket.create_connection((host, port), timeout=timeout):
        return {"status": "UP", "endpoint": f"{host}:{port}"}


def _check_airflow(host: str, port: int = 8080) -> Dict[str, object]:
    url = f"http://{host}:{port}/health"
    resp = requests.get(url, timeout=(3, 5))
    resp.raise_for_status()
    payload = resp.json()
    meta_status = payload.get("metadatabase", {}).get("status", "unknown")
    sched_status = payload.get("scheduler", {}).get("status", "unknown")
    if meta_status != "healthy" or sched_status != "healthy":
        raise RuntimeError(f"Airflow degraded (metadatabase={meta_status}, scheduler={sched_status})")
    return {"status": "UP", "endpoint": f"{url} (metadatabase=healthy, scheduler=healthy)"}


def _check_streamlit(host: str, port: int = 8501) -> Dict[str, object]:
    url = f"http://{host}:{port}/_stcore/health"
    resp = requests.get(url, timeout=(3, 5))
    resp.raise_for_status()
    return {"status": "UP", "endpoint": url}


def run_all_checks(
    override_host: str | None = None,
    include_streamlit: bool = False,
) -> List[Tuple[str, bool, str]]:
    ubuntu_host = override_host or UBUNTU_SERVER_HOST
    hdfs_host = override_host or HDFS_NAMENODE_HOST
    yarn_host = override_host or YARN_RM_HOST
    hive_host = override_host or HIVE_HOST
    pg_host = override_host or os.getenv("POSTGRES_HOST", "localhost")
    pg_port = int(os.getenv("POSTGRES_PORT", "5432"))

    checks: List[Tuple[str, Callable[[], Dict[str, object]], str]] = [
        (
            f"Ubuntu Server SSH ({ubuntu_host}:{UBUNTU_SSH_PORT})",
            lambda: _check_tcp(ubuntu_host, UBUNTU_SSH_PORT),
            "Check VirtualBox network/port forwarding for port 22 and `systemctl status ssh`.",
        ),
        (
            f"Hadoop HDFS WebHDFS ({hdfs_host}:{HDFS_WEBHDFS_PORT})",
            lambda: check_hdfs_health(host=hdfs_host, port=HDFS_WEBHDFS_PORT, user=HDFS_USER),
            "Run `start-dfs.sh` on Ubuntu Server and verify port 9870/9864 forwarding.",
        ),
        (
            f"Hadoop YARN ResourceManager ({yarn_host}:{YARN_RM_PORT})",
            lambda: check_yarn_health(host=yarn_host, port=YARN_RM_PORT),
            "Run `start-yarn.sh` on Ubuntu Server and verify port 8088 forwarding.",
        ),
        (
            f"Apache HiveServer2 ({hive_host}:{HIVE_PORT})",
            lambda: check_hive_health(host=hive_host, port=HIVE_PORT),
            "Start HiveServer2 (`nohup $HIVE_HOME/bin/hiveserver2 &`) and open port 10000.",
        ),
        (
            f"Apache Airflow Webserver ({ubuntu_host}:8080)",
            lambda: _check_airflow(ubuntu_host, 8080),
            "Run `docker compose up -d --build` and verify port 8080 forwarding.",
        ),
        (
            f"PostgreSQL Data Warehouse ({pg_host}:{pg_port})",
            lambda: _check_tcp(pg_host, pg_port),
            "Start PostgreSQL (`docker compose up -d postgres`) and check port 5432.",
        ),
    ]

    if include_streamlit:
        st_port = int(os.getenv("STREAMLIT_SERVER_PORT", "8501"))
        checks.append(
            (
                f"Streamlit Dashboard ({ubuntu_host}:{st_port})",
                lambda: _check_streamlit(ubuntu_host, st_port),
                "Launch Streamlit (`streamlit run dashboard/app.py`) and verify port 8501.",
            )
        )

    results: List[Tuple[str, bool, str]] = []
    for label, fn, hint in checks:
        try:
            info = fn()
            results.append((label, True, f"OK -> {info.get('endpoint', 'reachable')}"))
        except Exception as exc:
            results.append((label, False, f"FAILED ({exc.__class__.__name__}: {exc}) | Tip: {hint}"))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Test connectivity to Ubuntu Server, Hadoop, Hive, Airflow & Postgres.")
    parser.add_argument("--host", default=None, help="Override target Ubuntu Server IP / hostname for all checks")
    parser.add_argument("--include-streamlit", action="store_true", help="Also probe Streamlit health endpoint (:8501)")
    args = parser.parse_args()

    results = run_all_checks(override_host=args.host, include_streamlit=args.include_streamlit)
    print("\n=== Phnom Penh Data Engineering Stack Connection Check ===")
    passed = 0
    for label, ok, detail in results:
        tag = "[PASS]" if ok else "[FAIL]"
        if ok:
            passed += 1
        print(f" {tag} {label}\n        {detail}")

    print(f"\nSummary: {passed}/{len(results)} services reachable.")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
