#!/usr/bin/env bash
# ============================================================================
# 05_sync_roles.sh
# Runs automatically during fresh PostgreSQL container initialization to sync
# etl_writer & viz_reader passwords from .env and enforce least-privilege RBAC.
# For already-initialized databases, run: python scripts/sync_pg_roles.py
# ============================================================================

set -euo pipefail

ETL_USER="${ETL_WRITER_USER:-etl_writer}"
ETL_PASS="${ETL_WRITER_PASSWORD:-}"
VIZ_USER="${VIZ_READER_USER:-viz_reader}"
VIZ_PASS="${VIZ_READER_PASSWORD:-}"

psql -v ON_ERROR_STOP=1 \
     -v etl_user="${ETL_USER}" \
     -v etl_pass="${ETL_PASS}" \
     -v viz_user="${VIZ_USER}" \
     -v viz_pass="${VIZ_PASS}" \
     --username "${POSTGRES_USER}" \
     --dbname "${POSTGRES_DB}" <<'EOSQL'
SELECT set_config('pp.etl_user', :'etl_user', false);
SELECT set_config('pp.etl_pass', :'etl_pass', false);
SELECT set_config('pp.viz_user', :'viz_user', false);
SELECT set_config('pp.viz_pass', :'viz_pass', false);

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

    -- ETL writer: read/write staging & dw, owns mart materialized views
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

    -- Viz reader: strictly read-only on mart.*
    EXECUTE format('REVOKE ALL ON SCHEMA staging FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON SCHEMA dw FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA staging FROM %I', v_viz_user);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA dw FROM %I', v_viz_user);
    EXECUTE format('GRANT USAGE ON SCHEMA mart TO %I', v_viz_user);
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA mart TO %I', v_viz_user);
END $$;
EOSQL

echo "Synced RBAC passwords & privileges for ${ETL_USER} and ${VIZ_USER}."
