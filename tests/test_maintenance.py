"""Pytest regression suite for maintenance, RBAC, performance & reliability fixes."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
from bs4 import BeautifulSoup

from dashboard import data_loader
from scripts.backup_warehouse import prune_old_backups
from scripts.setup_env import build_env_values
from scripts.test_ubuntu_connections import _check_airflow
from src.config import PROJECT_ROOT, SQL_DIR, get_database_url
from src.extract.generate_sample_data import generate_dirty_web_listings
from src.extract.load_survey import extract_student_survey
from src.extract.scrape_portals import (
    _parse_khmer24,
    clear_robots_cache,
    is_sale_only_listing,
    is_scraping_allowed,
)
from src.load import export_powerbi, load_staging, run_pipeline
from src.load.hdfs_client import hdfs_put_file
from src.load.load_hive import render_hive_ddl
from src.load.load_warehouse import _ensure_warehouse_columns, refresh_reporting_views
from src.transform.clean_merge import (
    align_web_listings,
    parse_price_to_usd,
    scrub_amenities_text,
    standardize_property_type,
)
from src.transform.quality_rules import apply_all_quality_rules, safe_write_csv


def test_shophouse_and_usd_sale_price_fixes():
    assert standardize_property_type("Shophouse") == "Shophouse"
    assert standardize_property_type("Modern Shop House") == "Shophouse"
    assert standardize_property_type("Twin Villa") == "Borey/House"

    # Explicit USD stays USD so enforce_domain_bounds rejects stray sale prices
    assert parse_price_to_usd("$200,000", khr_rate=4050.0) == 200000.0
    assert parse_price_to_usd("150,000 USD", khr_rate=4050.0) == 150000.0
    # Unlabeled or explicit KHR still converts to USD
    assert parse_price_to_usd("1,620,000", khr_rate=4050.0) == 400.0
    assert parse_price_to_usd("1,620,000 KHR", khr_rate=4050.0) == 400.0


def test_khmer_amenities_normalized_and_flagged():
    raw_df = pd.DataFrame(
        [
            {
                "data_source": "Web_Listing",
                "source_portal": "Khmer24",
                "raw_title": "បន្ទប់ជួលស្អាត",
                "raw_price": "$220/month",
                "raw_location": "BKK1",
                "raw_property_type": "Shophouse",
                "raw_bedrooms": "1",
                "raw_area_sqm": "40 sqm",
                "raw_furnishing": "Fully Furnished",
                "raw_listing_date": "2026-12-17",
                "raw_amenities": "មានម៉ាស៊ីនត្រជាក់ វ៉ាយហ្វាយ ចំណត សន្តិសុខ 24/7",
                "raw_extra_contact": None,
                "image_url": None,
            }
        ]
    )
    scrubbed = scrub_amenities_text(raw_df.loc[0, "raw_amenities"])
    assert "aircon" in scrubbed and "wifi" in scrubbed and "parking" in scrubbed and "security" in scrubbed

    clean = apply_all_quality_rules(align_web_listings(raw_df, fallback_date="2026-12-17"))
    row = clean.iloc[0]
    assert row["property_type"] == "Shophouse"
    assert bool(row["has_aircon"]) is True
    assert bool(row["has_wifi"]) is True
    assert bool(row["has_parking"]) is True
    assert bool(row["has_security"]) is True


def test_khmer24_filters_sale_only_posts():
    assert is_sale_only_listing("Luxury Villa For Sale in BKK1") is True
    assert is_sale_only_listing("ផ្ទះលក់បន្ទាន់") is True
    assert is_sale_only_listing("Urgent sale condo") is True
    assert is_sale_only_listing("Apartment for rent in TK") is False
    assert is_sale_only_listing("ផ្ទះជួល 250$") is False
    assert is_sale_only_listing("House for rent or sale") is False

    html_doc = """
    <div>
      <a class="post"><p class="title">House For Sale</p><strong class="text-red-500">$180,000</strong><div class="date-location"><p>BKK1</p></div></a>
      <a class="post"><p class="title">ផ្ទះលក់បន្ទាន់</p><strong class="text-red-500">$95,000</strong><div class="date-location"><p>Sen Sok</p></div></a>
      <a class="post"><p class="title">Cozy Studio For Rent</p><strong class="text-red-500">$280</strong><div class="date-location"><p>Tuol Kouk</p></div></a>
    </div>
    """
    soup = BeautifulSoup(html_doc, "lxml")
    rows = _parse_khmer24(soup, {"name": "Khmer24", "default_property_type": "Studio/Apartment"}, "2026-12-17")
    assert len(rows) == 1
    assert rows[0]["raw_title"] == "Cozy Studio For Rent"


def test_survey_loader_refuses_synthetic_fallback_by_default(tmp_path: Path):
    missing = tmp_path / "does_not_exist.xlsx"
    with pytest.raises(FileNotFoundError):
        extract_student_survey(input_path=missing, batch_date="2026-12-17")
    assert not missing.exists()


def test_robots_txt_cached_per_domain():
    clear_robots_cache()
    calls = []

    class FakeResp:
        def __init__(self, status_code: int, text_body: str = ""):
            self.status_code = status_code
            self.text = text_body

    session = MagicMock()

    def fake_get(url, **kwargs):
        calls.append(url)
        if "missing.local" in url:
            return FakeResp(404)
        if "broken.local" in url:
            return FakeResp(500)
        return FakeResp(200, "User-agent: *\nDisallow: /private/\n")

    session.get.side_effect = fake_get

    assert is_scraping_allowed("https://portal.local/rent/1", session=session) is True
    assert is_scraping_allowed("https://portal.local/rent/2", session=session) is True
    assert is_scraping_allowed("https://portal.local/private/x", session=session) is False
    assert calls.count("https://portal.local/robots.txt") == 1

    assert is_scraping_allowed("https://missing.local/rent", session=session) is True
    assert is_scraping_allowed("https://broken.local/rent", session=session) is False
    clear_robots_cache()


def test_export_powerbi_prefers_dated_batch_over_latest(tmp_path: Path, monkeypatch):
    proc_dir = tmp_path / "processed"
    out_dir = tmp_path / "powerbi"
    dated_dir = proc_dir / "2026-12-01"
    dated_dir.mkdir(parents=True)

    df_dated = apply_all_quality_rules(
        align_web_listings(generate_dirty_web_listings(n_rows=20, batch_date="2026-12-01", seed=1), "2026-12-01")
    )
    df_latest = apply_all_quality_rules(
        align_web_listings(generate_dirty_web_listings(n_rows=45, batch_date="2026-12-15", seed=2), "2026-12-15")
    )
    df_dated.to_csv(dated_dir / "clean_rental_listings.csv", index=False)
    df_latest.to_csv(proc_dir / "clean_rental_listings_latest.csv", index=False)

    monkeypatch.setattr(export_powerbi, "DATA_PROCESSED_DIR", proc_dir)
    written = export_powerbi.export_star_schema_files(batch_date="2026-12-01", output_dir=out_dir)
    exported_fact = pd.read_csv(written["fact_rental_listings"])
    assert len(exported_fact) == len(df_dated)


def test_safe_write_csv_atomic_and_locked_fallback(tmp_path: Path, monkeypatch):
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    target = tmp_path / "out.csv"
    res = safe_write_csv(df, target)
    assert res == target
    assert target.exists()
    assert list(tmp_path.glob("*.tmp")) == []

    real_replace = __import__("os").replace

    def flaky_replace(src, dst):
        if Path(dst) == target:
            raise PermissionError("locked by Excel")
        return real_replace(src, dst)

    monkeypatch.setattr("src.transform.quality_rules.os.replace", flaky_replace)
    alt = safe_write_csv(df, target)
    assert alt == tmp_path / "out_latest.csv"
    assert alt.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_get_database_url_encodes_special_chars(monkeypatch):
    monkeypatch.setenv("ETL_WRITER_USER", "etl@user")
    monkeypatch.setenv("ETL_WRITER_PASSWORD", "p@ss:w#rd/1")
    monkeypatch.setenv("POSTGRES_HOST", "db.local")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "pp_db")
    url = get_database_url(role="etl")
    assert "etl%40user:p%40ss%3Aw%23rd%2F1@db.local:5432/pp_db" in url


def test_refresh_reporting_views_uses_separate_transactions_on_failure():
    tx_count = 0
    executed_sql = []

    class FakeConn:
        def __init__(self, tx_id: int):
            self.tx_id = tx_id
            self.aborted = False

        def execute(self, stmt):
            assert not self.aborted, "Executed SQL on an already-aborted PostgreSQL transaction!"
            sql_str = str(stmt)
            executed_sql.append((self.tx_id, sql_str))
            if sql_str.startswith("REFRESH MATERIALIZED VIEW CONCURRENTLY"):
                self.aborted = True
                raise RuntimeError("view has not been populated")
            if sql_str.startswith("REFRESH MATERIALIZED VIEW mart.vw_property_type_summary"):
                self.aborted = True
                raise RuntimeError("relation does not exist")

    class FakeEngine:
        @contextmanager
        def begin(self):
            nonlocal tx_count
            tx_count += 1
            yield FakeConn(tx_count)

    refresh_reporting_views(engine=FakeEngine())  # type: ignore[arg-type]
    # Must have recreated using 04_reporting_views.sql in a brand-new transaction
    assert any("CREATE MATERIALIZED VIEW mart.vw_district_rent_summary" in sql for _, sql in executed_sql)
    assert tx_count >= 4


def test_ensure_warehouse_columns_skips_alter_when_all_present():
    executed = []

    class FakeResult:
        def fetchall(self):
            return [
                ("dim_location", "latitude"),
                ("dim_location", "longitude"),
                ("dim_location", "benchmark_median_usd"),
                ("fact_rental_listings", "listing_title"),
                ("fact_rental_listings", "image_url"),
            ]

    class FakeConn:
        def execute(self, stmt):
            sql_str = str(stmt)
            executed.append(sql_str)
            return FakeResult()

    _ensure_warehouse_columns(FakeConn())
    assert len(executed) == 1
    assert "information_schema.columns" in executed[0]


def test_render_hive_ddl_custom_db_and_base_dir():
    sample_hql = "CREATE DATABASE IF NOT EXISTS phnom_penh_lake;\nLOCATION '/phnom_penh/silver';"
    rendered = render_hive_ddl(sample_hql, database="custom_lake", base_dir="/team_data/")
    assert "custom_lake" in rendered
    assert "LOCATION '/team_data/silver'" in rendered


def test_webhdfs_retries_transient_503_and_reopens_file(tmp_path: Path, monkeypatch):
    sample_csv = tmp_path / "data.csv"
    payload = b"a,b\n1,2\n"
    sample_csv.write_bytes(payload)
    uploaded_bodies = []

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
        if "op=MKDIRS" in url:
            return FakeResp(200, {"boolean": True})
        if "op=CREATE" in url and kwargs.get("allow_redirects") is False:
            return FakeResp(307, headers={"Location": "http://dn:9864/webhdfs/v1/x?op=CREATE"})
        body = kwargs["data"].read()
        uploaded_bodies.append(body)
        if len(uploaded_bodies) == 1:
            return FakeResp(503)
        return FakeResp(201)

    monkeypatch.setattr("src.load.hdfs_client.requests.put", fake_put)
    monkeypatch.setattr("src.load.hdfs_client.time.sleep", lambda _: None)

    res = hdfs_put_file(sample_csv, "/phnom_penh/silver/data.csv", mode="webhdfs", host="127.0.0.1")
    assert res["bytes"] == len(payload)
    assert uploaded_bodies == [payload, payload]


def test_prune_old_backups(tmp_path: Path):
    for i in range(1, 6):
        (tmp_path / f"db_2026120{i}_000000.sql.gz").write_bytes(b"x")
    removed = prune_old_backups(tmp_path, keep=2)
    assert len(removed) == 3
    remaining = sorted(p.name for p in tmp_path.glob("*.sql.gz"))
    assert remaining == ["db_20261204_000000.sql.gz", "db_20261205_000000.sql.gz"]


def test_data_loader_uses_viz_role_and_airflow_health_checks_scheduler(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("DATA_SOURCE_PREFERENCE", "auto")
    monkeypatch.setattr(data_loader, "_get_streamlit_secret_db_url", lambda: None)
    urls = data_loader._candidate_db_urls()
    assert urls and urls[0][0] == "viz"

    class FakeHealth:
        def __init__(self, sched: str):
            self._sched = sched

        def raise_for_status(self):
            pass

        def json(self):
            return {"metadatabase": {"status": "healthy"}, "scheduler": {"status": self._sched}}

    monkeypatch.setattr("scripts.test_ubuntu_connections.requests.get", lambda *a, **k: FakeHealth("unhealthy"))
    with pytest.raises(RuntimeError):
        _check_airflow("localhost")


def test_repo_hygiene_docs_sql_and_shell_lf():
    # Required docs exist
    for rel in [
        "docs/MAINTENANCE.md",
        "docs/PERFORMANCE_AND_RELIABILITY.md",
        "docs/USER_REQUEST_LOG.md",
        "docs/Data_engineering_draft.md",
        "docs/Data_visualization.md",
        "docs/Statistical_data_analysis.md",
        ".gitattributes",
        ".env.example",
        ".github/workflows/ci.yml",
    ]:
        assert (PROJECT_ROOT / rel).exists(), f"Missing {rel}"

    # SQL quality script fixed printf typo and adds audit log
    dq_sql = (SQL_DIR / "03_data_quality.sql").read_text(encoding="utf-8")
    assert "%.2f" not in dq_sql
    assert "dw.dq_audit_log" in dq_sql

    # Reporting views define unique index on vw_property_type_summary and mart.vw_rental_listings
    mart_sql = (SQL_DIR / "04_reporting_views.sql").read_text(encoding="utf-8")
    assert "idx_mart_property_type_combo" in mart_sql
    assert "mart.vw_rental_listings" in mart_sql

    # All bash scripts must use LF line endings (no CR bytes)
    for sh_path in list((PROJECT_ROOT / "scripts").glob("*.sh")) + list(SQL_DIR.glob("*.sh")):
        assert b"\r" not in sh_path.read_bytes(), f"{sh_path} contains CRLF line endings"

    # Airflow DAG includes timeouts and failure callback
    dag_text = (PROJECT_ROOT / "dags" / "phnom_penh_etl_dag.py").read_text(encoding="utf-8")
    assert "execution_timeout" in dag_text
    assert "dagrun_timeout" in dag_text
    assert "on_failure_callback" in dag_text

    # setup_env includes new alert keys
    vals = build_env_values({}, regenerate=False)
    assert vals["AIRFLOW_EMAIL_ON_FAILURE"] == "false"
    assert "ALERT_WEBHOOK_URL" in vals


def test_staging_load_runs_truncate_and_insert_in_same_transaction(tmp_path: Path, monkeypatch):
    raw_dir = tmp_path / "2026-12-17"
    raw_dir.mkdir()
    pd.DataFrame([{"data_source": "Web_Listing", "source_portal": "Khmer24", "raw_title": "Room"}]).to_csv(
        raw_dir / "web_listings.csv", index=False
    )
    monkeypatch.setattr(load_staging, "get_batch_dir", lambda d: raw_dir)

    events = []

    class FakeConn:
        def execute(self, stmt):
            events.append(("exec", str(stmt).strip()))

    fake_conn = FakeConn()

    class FakeEngine:
        @contextmanager
        def begin(self):
            events.append(("begin",))
            try:
                yield fake_conn
                events.append(("commit",))
            except Exception:
                events.append(("rollback",))
                raise

    def fake_to_sql(self, name, con, **kwargs):
        assert con is fake_conn, "to_sql must run inside the TRUNCATE transaction connection!"
        assert kwargs.get("method") == "multi"
        assert kwargs.get("chunksize") == 500
        events.append(("to_sql", name))
        raise RuntimeError("simulated insert crash")

    monkeypatch.setattr(pd.DataFrame, "to_sql", fake_to_sql)
    with pytest.raises(RuntimeError, match="simulated insert crash"):
        load_staging.load_raw_files_to_staging(batch_date="2026-12-17", engine=FakeEngine())  # type: ignore[arg-type]

    assert events[0] == ("begin",)
    assert events[-1] == ("rollback",)
    assert ("to_sql", "stg_web_listings") in events


def test_run_pipeline_cli_supports_without_hadoop_hive(monkeypatch):
    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(run_pipeline, "run_end_to_end", fake_run)
    monkeypatch.setattr("sys.argv", ["run_pipeline", "--batch-date", "2026-12-17", "--skip-db", "--without-hadoop-hive"])
    run_pipeline.main()
    assert captured["with_hadoop_hive"] is False
    assert captured["skip_db"] is True
