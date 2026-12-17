"""Automated Pytest suite for Hadoop HDFS, YARN MapReduce, Apache Hive, Airflow DAG & Ubuntu setup."""

from __future__ import annotations

import ast
import io
from pathlib import Path

from scripts.setup_env import build_env_values
from src.config import PROJECT_ROOT, SQL_DIR
from src.extract.generate_sample_data import generate_dirty_web_listings
from src.load.hdfs_client import (
    _rewrite_redirect_host,
    build_hdfs_paths,
    hdfs_put_file,
)
from src.load.load_hive import (
    build_add_partition_statements,
    build_hive_jdbc_url,
    split_hql_statements,
)
from src.transform.clean_merge import align_web_listings
from src.transform.quality_rules import apply_all_quality_rules
from src.transform.yarn_district_summary import map_lines, reduce_lines


def test_hdfs_medallion_paths_and_redirect_rewrite():
    paths = build_hdfs_paths("2026-12-08", base_dir="/phnom_penh/")
    assert paths["bronze_web_file"] == "/phnom_penh/bronze/web/dt=2026-12-08/web_listings.csv"
    assert paths["silver_file"] == "/phnom_penh/silver/dt=2026-12-08/clean_rental_listings.csv"
    assert paths["gold_yarn_dir"] == "/phnom_penh/gold/yarn_district_summary/dt=2026-12-08"

    rewritten = _rewrite_redirect_host(
        "http://ubuntu-vm-internal:9864/webhdfs/v1/phnom_penh/silver/file.csv?op=CREATE&namenoderpcaddress=0.0.0.0:9000",
        "192.168.1.50",
    )
    assert rewritten.startswith("http://192.168.1.50:9864/webhdfs/v1/phnom_penh/silver/file.csv?")
    assert "op=CREATE" in rewritten


def test_webhdfs_two_step_upload_handshake(tmp_path: Path, monkeypatch):
    sample_csv = tmp_path / "web_listings.csv"
    sample_csv.write_text("col1,col2\nval1,val2\n", encoding="utf-8")

    calls = []

    class FakeResp:
        def __init__(self, status_code: int, json_body=None, headers=None):
            self.status_code = status_code
            self._json = json_body or {}
            self.headers = headers or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._json

    def fake_put(url, **kwargs):
        calls.append((url, kwargs.get("allow_redirects")))
        if "op=MKDIRS" in url:
            return FakeResp(200, {"boolean": True})
        if "op=CREATE" in url and kwargs.get("allow_redirects") is False:
            return FakeResp(
                307,
                headers={"Location": "http://internal-dn:9864/webhdfs/v1/phnom_penh/bronze/web/dt=2026-12-08/web_listings.csv?op=CREATE"},
            )
        return FakeResp(201)

    monkeypatch.setattr("src.load.hdfs_client.requests.put", fake_put)

    res = hdfs_put_file(
        sample_csv,
        "/phnom_penh/bronze/web/dt=2026-12-08/web_listings.csv",
        mode="webhdfs",
        host="192.168.1.50",
        port=9870,
        user="hadoop",
    )
    assert res["mode"] == "webhdfs"
    assert res["bytes"] == sample_csv.stat().st_size
    assert len(calls) == 3
    assert "op=MKDIRS" in calls[0][0]
    assert "op=CREATE" in calls[1][0] and calls[1][1] is False
    assert calls[2][0].startswith("http://192.168.1.50:9864/")


def test_yarn_mapreduce_mapper_and_reducer_on_cleaned_schema():
    df_web = generate_dirty_web_listings(n_rows=80, batch_date="2026-12-08", seed=11)
    clean = apply_all_quality_rules(align_web_listings(df_web, fallback_date="2026-12-08"))

    buf = io.StringIO()
    clean.to_csv(buf, index=False)
    csv_lines = buf.getvalue().splitlines()

    mapped = sorted(map_lines(csv_lines))
    assert len(mapped) == len(clean)

    reduced = list(reduce_lines(mapped))
    assert len(reduced) == clean["district_khan"].nunique()

    total_sum = 0
    for line in reduced:
        parts = line.split(",")
        assert len(parts) == 8
        total_sum += int(parts[1])
        assert int(parts[1]) == int(parts[2]) + int(parts[3])
        assert float(parts[4]) > 0 and float(parts[5]) > 0
    assert total_sum == len(clean)


def test_hive_ddl_and_partition_statements():
    hql_path = SQL_DIR / "05_hive_datalake.hql"
    assert hql_path.exists()

    stmts = split_hql_statements(hql_path.read_text(encoding="utf-8"))
    assert len(stmts) == 5
    assert "CREATE DATABASE IF NOT EXISTS phnom_penh_lake" in stmts[0]
    assert "bronze_web_listings" in stmts[1]
    assert "silver_rental_listings" in stmts[2]
    assert "gold_yarn_district_summary" in stmts[3]
    assert "vw_hive_district_rent_summary" in stmts[4]

    parts = build_add_partition_statements("2026-12-08", base_dir="/phnom_penh", database="phnom_penh_lake", include_gold=True)
    assert len(parts) == 3
    assert "PARTITION (dt='2026-12-08') LOCATION '/phnom_penh/bronze/web/dt=2026-12-08'" in parts[0]
    assert "PARTITION (dt='2026-12-08') LOCATION '/phnom_penh/silver/dt=2026-12-08'" in parts[1]
    assert "PARTITION (dt='2026-12-08') LOCATION '/phnom_penh/gold/yarn_district_summary/dt=2026-12-08'" in parts[2]
    assert build_hive_jdbc_url("192.168.1.50", 10000, "phnom_penh_lake") == "jdbc:hive2://192.168.1.50:10000/phnom_penh_lake"


def test_setup_env_includes_hadoop_hive_ubuntu_keys_and_dag_syntax():
    vals = build_env_values({}, regenerate=False)
    for key in [
        "ENABLE_HADOOP_HIVE",
        "UBUNTU_SERVER_HOST",
        "HDFS_NAMENODE_HOST",
        "HDFS_WEBHDFS_PORT",
        "YARN_RM_HOST",
        "YARN_RM_PORT",
        "HIVE_HOST",
        "HIVE_PORT",
        "HIVE_DATABASE",
    ]:
        assert key in vals and vals[key] != ""

    dag_path = PROJECT_ROOT / "dags" / "phnom_penh_etl_dag.py"
    dag_source = dag_path.read_text(encoding="utf-8")
    ast.parse(dag_source)
    assert "upload_raw_to_hdfs_bronze" in dag_source
    assert "upload_clean_to_hdfs_silver" in dag_source
    assert "run_yarn_summary_job" in dag_source
    assert "register_hive_datalake" in dag_source
