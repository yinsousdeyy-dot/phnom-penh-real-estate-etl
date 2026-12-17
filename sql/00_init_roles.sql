-- ============================================================================
-- 00_init_roles.sql
-- Initializes Airflow metadata DB, logical schemas (staging, dw, mart),
-- and Role-Based Access Control (RBAC):
--   - etl_writer : Read/Write access for Apache Airflow ETL tasks
--   - viz_reader : Restricted Read-Only access to mart views for Streamlit/Power BI
-- ============================================================================

-- Create separate Airflow metadata database inside PostgreSQL if absent
SELECT 'CREATE DATABASE airflow_meta'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'airflow_meta')\gexec

-- Create logical schemas in the Data Warehouse database
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS mart;

-- Create RBAC roles idempotently (placeholder passwords are immediately synced
-- from .env by sql/05_sync_roles.sh on init or scripts/sync_pg_roles.py anytime)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'etl_writer') THEN
        CREATE ROLE etl_writer LOGIN PASSWORD 'change_me_etl_password';
    END IF;

    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'viz_reader') THEN
        CREATE ROLE viz_reader LOGIN PASSWORD 'change_me_viz_password';
    END IF;
END $$;

-- Grant ETL writer privileges across staging, dw, and mart
GRANT USAGE, CREATE ON SCHEMA staging TO etl_writer;
GRANT USAGE, CREATE ON SCHEMA dw TO etl_writer;
GRANT USAGE, CREATE ON SCHEMA mart TO etl_writer;

ALTER DEFAULT PRIVILEGES IN SCHEMA staging
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO etl_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA staging
    GRANT USAGE, SELECT ON SEQUENCES TO etl_writer;

ALTER DEFAULT PRIVILEGES IN SCHEMA dw
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO etl_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA dw
    GRANT USAGE, SELECT ON SEQUENCES TO etl_writer;

ALTER DEFAULT PRIVILEGES IN SCHEMA mart
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO etl_writer;

-- Grant Viz Reader strictly read-only privileges on mart schema ONLY
REVOKE ALL ON SCHEMA staging FROM viz_reader;
REVOKE ALL ON SCHEMA dw FROM viz_reader;
GRANT USAGE ON SCHEMA mart TO viz_reader;

ALTER DEFAULT PRIVILEGES IN SCHEMA mart
    GRANT SELECT ON TABLES TO viz_reader;

-- Ensure etl_writer owns & can refresh materialized views created later
ALTER DEFAULT PRIVILEGES IN SCHEMA mart
    GRANT USAGE, SELECT ON SEQUENCES TO etl_writer;
