"""Synchronize PostgreSQL RBAC role passwords & grants from .env.

Safe to run anytime against a fresh or already-initialized PostgreSQL container
(for example right after running `python scripts/setup_env.py --regenerate`).

Usage:
    python scripts/sync_pg_roles.py
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import SQL_DIR, create_db_engine

logger = logging.getLogger(__name__)

SYNC_ROLES_DO_SQL = """
DO $$
DECLARE
    v_etl_user TEXT := current_setting('pp.etl_user');
    v_etl_pass TEXT := current_setting('pp.etl_pass');
    v_viz_user TEXT := current_setting('pp.viz_user');
    v_viz_pass TEXT := current_setting('pp.viz_pass');
BEGIN
    IF v_etl_pass <> '' THEN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = v_etl_user) THEN
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', v_etl_user, v_etl_pass);
        ELSE
            EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L', v_etl_user, v_etl_pass);
        END IF;
    END IF;

    IF v_viz_pass <> '' THEN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = v_viz_user) THEN
            EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', v_viz_user, v_viz_pass);
        ELSE
            EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L', v_viz_user, v_viz_pass);
        END IF;
    END IF;

    EXECUTE format('GRANT USAGE, CREATE ON SCHEMA staging, dw, mart TO %I', v_etl_user);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA staging TO %I', v_etl_user);
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA staging TO %I', v_etl_user);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA dw TO %I', v_etl_user);
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dw TO %I', v_etl_user);
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA mart TO %I', v_etl_user);

    IF to_regclass('mart.vw_district_rent_summary') IS NOT NULL THEN
        EXECUTE format('ALTER MATERIALIZED VIEW mart.vw_district_rent_summary OWNER TO %I', v_etl_user);
        EXECUTE format('GRANT SELECT ON mart.vw_district_rent_summary TO %I', v_viz_user);
    END IF;
    IF to_regclass('mart.vw_property_type_summary') IS NOT NULL THEN
        EXECUTE format('ALTER MATERIALIZED VIEW mart.vw_property_type_summary OWNER TO %I', v_etl_user);
        EXECUTE format('GRANT SELECT ON mart.vw_property_type_summary TO %I', v_viz_user);
    END IF;
    IF to_regclass('mart.vw_student_budget_vs_supply') IS NOT NULL THEN
        EXECUTE format('ALTER MATERIALIZED VIEW mart.vw_student_budget_vs_supply OWNER TO %I', v_etl_user);
        EXECUTE format('GRANT SELECT ON mart.vw_student_budget_vs_supply TO %I', v_viz_user);
    END IF;
    IF to_regclass('mart.vw_rental_listings') IS NOT NULL THEN
        EXECUTE format('ALTER VIEW mart.vw_rental_listings OWNER TO %I', v_etl_user);
    END IF;
    IF to_regclass('mart.vw_dim_location') IS NOT NULL THEN
        EXECUTE format('ALTER VIEW mart.vw_dim_location OWNER TO %I', v_etl_user);
    END IF;
    IF to_regclass('mart.vw_dim_property_type') IS NOT NULL THEN
        EXECUTE format('ALTER VIEW mart.vw_dim_property_type OWNER TO %I', v_etl_user);
    END IF;
    IF to_regclass('mart.vw_dim_date') IS NOT NULL THEN
        EXECUTE format('ALTER VIEW mart.vw_dim_date OWNER TO %I', v_etl_user);
    END IF;
    IF to_regclass('mart.vw_dim_source') IS NOT NULL THEN
        EXECUTE format('ALTER VIEW mart.vw_dim_source OWNER TO %I', v_etl_user);
    END IF;

    EXECUTE format('REVOKE ALL ON SCHEMA staging FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON SCHEMA dw FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA staging FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA dw FROM %I', v_viz_user);
    EXECUTE format('GRANT USAGE ON SCHEMA mart TO %I', v_viz_user);
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA mart TO %I', v_viz_user);
END $$;
"""


def sync_roles(engine: Engine | None = None, apply_mart_views: bool = False) -> None:
    """Sync etl_writer & viz_reader passwords and grants using the admin connection."""
    etl_user = os.getenv("ETL_WRITER_USER", "etl_writer").strip()
    etl_pass = os.getenv("ETL_WRITER_PASSWORD", "").strip()
    viz_user = os.getenv("VIZ_READER_USER", "viz_reader").strip()
    viz_pass = os.getenv("VIZ_READER_PASSWORD", "").strip()

    if not etl_pass or not viz_pass:
        raise ValueError(
            "ETL_WRITER_PASSWORD and VIZ_READER_PASSWORD must be set in .env. "
            "Run `python scripts/setup_env.py` first."
        )

    owns_engine = engine is None
    db_engine = engine or create_db_engine(role="admin")
    try:
        with db_engine.begin() as conn:
            if apply_mart_views:
                views_sql = (SQL_DIR / "04_reporting_views.sql").read_text(encoding="utf-8")
                conn.execute(text(views_sql))
            conn.execute(text("SELECT set_config('pp.etl_user', :u, true);"), {"u": etl_user})
            conn.execute(text("SELECT set_config('pp.etl_pass', :p, true);"), {"p": etl_pass})
            conn.execute(text("SELECT set_config('pp.viz_user', :u, true);"), {"u": viz_user})
            conn.execute(text("SELECT set_config('pp.viz_pass', :p, true);"), {"p": viz_pass})
            conn.execute(text(SYNC_ROLES_DO_SQL))
    finally:
        if owns_engine:
            db_engine.dispose()

    logger.info("Synced RBAC credentials and privileges for '%s' and '%s'.", etl_user, viz_user)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    apply_views = "--apply-views" in sys.argv[1:]
    sync_roles(apply_mart_views=apply_views)
    print("PostgreSQL RBAC role sync complete.")


if __name__ == "__main__":
    main()
