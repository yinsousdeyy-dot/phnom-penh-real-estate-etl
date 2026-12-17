"""Hadoop HDFS Data Lake client (WebHDFS REST API + hdfs CLI) and YARN job runner.

Supports two execution modes automatically:
  - 'webhdfs': Pure-HTTP uploads via Hadoop NameNode WebHDFS (:9870) — works remotely
               from Docker Airflow containers or Windows laptops to Ubuntu Server.
  - 'cli'    : Native `hdfs dfs` commands when running directly on Ubuntu Server.

Medallion HDFS layout (partitioned for Apache Hive):
  /phnom_penh/bronze/web/dt=YYYY-MM-DD/web_listings.csv
  /phnom_penh/bronze/survey/dt=YYYY-MM-DD/student_survey.csv
  /phnom_penh/silver/dt=YYYY-MM-DD/clean_rental_listings.csv
  /phnom_penh/gold/yarn_district_summary/dt=YYYY-MM-DD/
"""

from __future__ import annotations

import glob
import logging
import os
import shutil
import subprocess
import time
from datetime import date
from pathlib import Path
from typing import Callable, Dict
from urllib.parse import urlparse, urlunparse

import requests

from src.config import (
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    HADOOP_HOME,
    HDFS_BASE_DIR,
    HDFS_MODE,
    HDFS_NAMENODE_HOST,
    HDFS_USER,
    HDFS_WEBHDFS_PORT,
    PROJECT_ROOT,
    YARN_RM_HOST,
    YARN_RM_PORT,
    get_batch_dir,
)

logger = logging.getLogger(__name__)


def build_hdfs_paths(batch_date: str | None = None, base_dir: str = HDFS_BASE_DIR) -> Dict[str, str]:
    """Return canonical Hive-compatible Medallion HDFS paths for a batch date."""
    run_date = batch_date or date.today().isoformat()
    root = "/" + base_dir.strip("/")
    return {
        "base_dir": root,
        "bronze_web_root": f"{root}/bronze/web",
        "bronze_web_dir": f"{root}/bronze/web/dt={run_date}",
        "bronze_web_file": f"{root}/bronze/web/dt={run_date}/web_listings.csv",
        "bronze_survey_root": f"{root}/bronze/survey",
        "bronze_survey_dir": f"{root}/bronze/survey/dt={run_date}",
        "bronze_survey_file": f"{root}/bronze/survey/dt={run_date}/student_survey.csv",
        "silver_root": f"{root}/silver",
        "silver_dir": f"{root}/silver/dt={run_date}",
        "silver_file": f"{root}/silver/dt={run_date}/clean_rental_listings.csv",
        "gold_yarn_root": f"{root}/gold/yarn_district_summary",
        "gold_yarn_dir": f"{root}/gold/yarn_district_summary/dt={run_date}",
    }


def _webhdfs_url(
    hdfs_path: str,
    op: str,
    host: str = HDFS_NAMENODE_HOST,
    port: int = HDFS_WEBHDFS_PORT,
    user: str = HDFS_USER,
    extra_params: Dict[str, str] | None = None,
) -> str:
    clean_path = "/" + hdfs_path.lstrip("/")
    params = f"user.name={user}&op={op}"
    if extra_params:
        for k, v in extra_params.items():
            params += f"&{k}={v}"
    return f"http://{host}:{port}/webhdfs/v1{clean_path}?{params}"


def _rewrite_redirect_host(redirect_url: str, namenode_host: str) -> str:
    """Rewrite internal DataNode hostnames returned by 307 redirects for Docker/VirtualBox NAT."""
    parsed = urlparse(redirect_url)
    target_port = parsed.port
    netloc = f"{namenode_host}:{target_port}" if target_port else namenode_host
    return urlunparse(parsed._replace(netloc=netloc))


def resolve_hdfs_mode(mode: str | None = None, host: str = HDFS_NAMENODE_HOST) -> str:
    """Choose 'cli' if local hdfs binary exists on localhost, else 'webhdfs'."""
    selected = (mode or HDFS_MODE or "auto").lower()
    if selected in {"cli", "webhdfs"}:
        return selected
    if shutil.which("hdfs") and host in {"localhost", "127.0.0.1"}:
        return "cli"
    return "webhdfs"


def _run_hdfs_cli(args: list[str]) -> str:
    cmd = ["hdfs", "dfs", *args]
    logger.info("Executing HDFS CLI: %s", " ".join(cmd))
    res = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return res.stdout.strip()


_TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


def _call_with_retry(
    fn: Callable[[], requests.Response],
    attempts: int = 3,
    backoff_seconds: float = 0.5,
) -> requests.Response:
    """Retry transient WebHDFS network or 5xx/429 responses with exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            resp = fn()
            if getattr(resp, "status_code", 0) in _TRANSIENT_HTTP_CODES and attempt < attempts:
                delay = backoff_seconds * (2 ** (attempt - 1))
                logger.warning("Transient HTTP %s from WebHDFS; retrying in %.1fs (%d/%d).", resp.status_code, delay, attempt, attempts)
                time.sleep(delay)
                continue
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt >= attempts:
                raise
            delay = backoff_seconds * (2 ** (attempt - 1))
            logger.warning("WebHDFS request error (%s); retrying in %.1fs (%d/%d).", exc, delay, attempt, attempts)
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


def hdfs_mkdir(
    hdfs_dir: str,
    mode: str | None = None,
    host: str = HDFS_NAMENODE_HOST,
    port: int = HDFS_WEBHDFS_PORT,
    user: str = HDFS_USER,
) -> None:
    """Create an HDFS directory idempotently (equivalent to `hdfs dfs -mkdir -p`)."""
    active_mode = resolve_hdfs_mode(mode, host)
    if active_mode == "cli":
        _run_hdfs_cli(["-mkdir", "-p", hdfs_dir])
        return

    url = _webhdfs_url(hdfs_dir, op="MKDIRS", host=host, port=port, user=user)
    resp = _call_with_retry(lambda: requests.put(url, timeout=(5, 15)))
    resp.raise_for_status()
    payload = resp.json()
    if not payload.get("boolean", False):
        raise RuntimeError(f"WebHDFS MKDIRS failed for {hdfs_dir}: {payload}")


def hdfs_put_file(
    local_path: str | Path,
    hdfs_dest: str,
    overwrite: bool = True,
    mode: str | None = None,
    host: str = HDFS_NAMENODE_HOST,
    port: int = HDFS_WEBHDFS_PORT,
    user: str = HDFS_USER,
) -> Dict[str, object]:
    """Upload a local file to HDFS (auto-creates parent directory)."""
    src = Path(local_path)
    if not src.exists():
        raise FileNotFoundError(f"Local file not found for HDFS upload: {src}")

    parent_dir = str(Path(hdfs_dest).parent).replace("\\", "/")
    hdfs_mkdir(parent_dir, mode=mode, host=host, port=port, user=user)

    active_mode = resolve_hdfs_mode(mode, host)
    size_bytes = src.stat().st_size

    if active_mode == "cli":
        put_args = ["-put", "-f" if overwrite else "", str(src), hdfs_dest]
        _run_hdfs_cli([a for a in put_args if a])
    else:
        create_url = _webhdfs_url(
            hdfs_dest,
            op="CREATE",
            host=host,
            port=port,
            user=user,
            extra_params={"overwrite": "true" if overwrite else "false"},
        )
        init_resp = _call_with_retry(lambda: requests.put(create_url, allow_redirects=False, timeout=(5, 15)))
        if init_resp.status_code not in {307, 201}:
            init_resp.raise_for_status()
        if init_resp.status_code == 307:
            upload_url = _rewrite_redirect_host(init_resp.headers["Location"], host)

            def _upload_once() -> requests.Response:
                with src.open("rb") as fh:
                    return requests.put(
                        upload_url,
                        data=fh,
                        headers={"Content-Type": "application/octet-stream"},
                        timeout=(5, 60),
                    )

            put_resp = _call_with_retry(_upload_once)
            put_resp.raise_for_status()

    logger.info("Uploaded %s (%d bytes) -> hdfs://%s (%s)", src.name, size_bytes, hdfs_dest, active_mode)
    return {
        "local_path": str(src),
        "hdfs_path": hdfs_dest,
        "bytes": size_bytes,
        "mode": active_mode,
    }


def hdfs_remove_path(
    hdfs_path: str,
    recursive: bool = True,
    mode: str | None = None,
    host: str = HDFS_NAMENODE_HOST,
    port: int = HDFS_WEBHDFS_PORT,
    user: str = HDFS_USER,
) -> None:
    """Remove an HDFS path if it exists (used before re-running YARN MapReduce output dirs)."""
    active_mode = resolve_hdfs_mode(mode, host)
    if active_mode == "cli":
        flags = ["-rm", "-r", "-f", hdfs_path] if recursive else ["-rm", "-f", hdfs_path]
        _run_hdfs_cli(flags)
        return

    url = _webhdfs_url(
        hdfs_path,
        op="DELETE",
        host=host,
        port=port,
        user=user,
        extra_params={"recursive": "true" if recursive else "false"},
    )
    resp = _call_with_retry(lambda: requests.delete(url, timeout=(5, 15)))
    resp.raise_for_status()


def check_hdfs_health(
    host: str = HDFS_NAMENODE_HOST,
    port: int = HDFS_WEBHDFS_PORT,
    user: str = HDFS_USER,
) -> Dict[str, object]:
    """Verify NameNode WebHDFS connectivity by inspecting `/` status."""
    url = _webhdfs_url("/", op="GETFILESTATUS", host=host, port=port, user=user)
    resp = requests.get(url, timeout=(5, 10))
    resp.raise_for_status()
    return {"status": "UP", "endpoint": f"http://{host}:{port}", "root": resp.json().get("FileStatus", {})}


def check_yarn_health(
    host: str = YARN_RM_HOST,
    port: int = YARN_RM_PORT,
) -> Dict[str, object]:
    """Verify YARN ResourceManager REST API health (`:8088/ws/v1/cluster/info`)."""
    url = f"http://{host}:{port}/ws/v1/cluster/info"
    resp = requests.get(url, timeout=(5, 10))
    resp.raise_for_status()
    info = resp.json().get("clusterInfo", {})
    return {
        "status": "UP",
        "endpoint": f"http://{host}:{port}",
        "state": info.get("state", "UNKNOWN"),
        "hadoop_version": info.get("hadoopVersion", "unknown"),
    }


def upload_raw_web_to_hdfs(batch_date: str | None = None) -> Dict[str, object]:
    """Archive untouched raw scraped web_listings.csv into HDFS Bronze zone."""
    run_date = batch_date or date.today().isoformat()
    local_csv = get_batch_dir(run_date, base_dir=DATA_RAW_DIR) / "web_listings.csv"
    paths = build_hdfs_paths(run_date)
    return hdfs_put_file(local_csv, paths["bronze_web_file"], overwrite=True)


def upload_survey_to_hdfs(batch_date: str | None = None) -> Dict[str, object] | None:
    """Archive PII-stripped student_survey.csv into HDFS Bronze zone if present."""
    run_date = batch_date or date.today().isoformat()
    local_csv = get_batch_dir(run_date, base_dir=DATA_RAW_DIR) / "student_survey.csv"
    if not local_csv.exists():
        logger.info("No student_survey.csv for batch %s; skipping HDFS survey upload.", run_date)
        return None
    paths = build_hdfs_paths(run_date)
    return hdfs_put_file(local_csv, paths["bronze_survey_file"], overwrite=True)


def upload_clean_to_hdfs(batch_date: str | None = None) -> Dict[str, object]:
    """Archive cleaned warehouse-ready dataset into HDFS Silver zone (Hive-partitioned)."""
    run_date = batch_date or date.today().isoformat()
    local_csv = get_batch_dir(run_date, base_dir=DATA_PROCESSED_DIR) / "clean_rental_listings.csv"
    if not local_csv.exists():
        local_csv = DATA_PROCESSED_DIR / "clean_rental_listings_latest.csv"
    paths = build_hdfs_paths(run_date)
    return hdfs_put_file(local_csv, paths["silver_file"], overwrite=True)


def _find_hadoop_streaming_jar(hadoop_home: str = HADOOP_HOME) -> str | None:
    patterns = [
        os.path.join(hadoop_home, "share", "hadoop", "tools", "lib", "hadoop-streaming-*.jar"),
        "/usr/local/hadoop/share/hadoop/tools/lib/hadoop-streaming-*.jar",
        "/opt/hadoop/share/hadoop/tools/lib/hadoop-streaming-*.jar",
    ]
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    return None


def run_yarn_district_summary_job(batch_date: str | None = None) -> Dict[str, object]:
    """Run Hadoop Streaming MapReduce job on YARN summarizing Silver listings by Khan."""
    run_date = batch_date or date.today().isoformat()
    paths = build_hdfs_paths(run_date)
    hadoop_bin = shutil.which("hadoop")
    streaming_jar = _find_hadoop_streaming_jar()

    if not hadoop_bin or not streaming_jar:
        yarn_status = None
        try:
            yarn_status = check_yarn_health()
        except Exception as exc:
            logger.warning("YARN REST check failed: %s", exc)
        logger.warning(
            "Local `hadoop` binary or hadoop-streaming jar not found on this host "
            "(run natively on Ubuntu Server to submit YARN MapReduce). YARN REST=%s",
            yarn_status,
        )
        return {
            "status": "SKIPPED_NO_LOCAL_HADOOP_CLI",
            "input_hdfs": paths["silver_file"],
            "output_hdfs": paths["gold_yarn_dir"],
            "yarn_rest": yarn_status,
        }

    hdfs_remove_path(paths["gold_yarn_dir"], recursive=True)
    job_script = PROJECT_ROOT / "src" / "transform" / "yarn_district_summary.py"

    cmd = [
        hadoop_bin,
        "jar",
        streaming_jar,
        "-D",
        f"mapreduce.job.name=phnom_penh_district_summary_{run_date}",
        "-files",
        str(job_script),
        "-input",
        paths["silver_file"],
        "-output",
        paths["gold_yarn_dir"],
        "-mapper",
        "python3 yarn_district_summary.py --role mapper",
        "-reducer",
        "python3 yarn_district_summary.py --role reducer",
    ]
    logger.info("Submitting YARN MapReduce job: %s", " ".join(cmd))
    subprocess.run(cmd, check=True)
    return {
        "status": "SUCCEEDED",
        "input_hdfs": paths["silver_file"],
        "output_hdfs": paths["gold_yarn_dir"],
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print("HDFS Health:", check_hdfs_health())
    print("YARN Health:", check_yarn_health())
