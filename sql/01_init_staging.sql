-- ============================================================================
-- 01_init_staging.sql
-- Raw Staging Layer (PostgreSQL staging schema)
-- Stores raw ingested records untouched with ingestion_timestamp audit column.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS staging.stg_web_listings (
    staging_id          BIGSERIAL PRIMARY KEY,
    batch_date          DATE NOT NULL,
    data_source         TEXT,
    source_portal       TEXT,
    raw_title           TEXT,
    raw_price           TEXT,
    raw_location        TEXT,
    raw_property_type   TEXT,
    raw_bedrooms        TEXT,
    raw_area_sqm        TEXT,
    raw_furnishing      TEXT,
    raw_listing_date    TEXT,
    raw_amenities       TEXT,
    raw_extra_contact   TEXT,
    image_url           TEXT,
    ingestion_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS staging.stg_student_survey (
    staging_id          BIGSERIAL PRIMARY KEY,
    batch_date          DATE NOT NULL,
    data_source         TEXT,
    khan_name           TEXT,
    house_type          TEXT,
    survey_rent         TEXT,
    room_dimension      TEXT,
    room_count          TEXT,
    furnishing_status   TEXT,
    submitted_date      TEXT,
    amenities_selected  TEXT,
    commute_minutes     TEXT,
    satisfaction_rating TEXT,
    optional_notes      TEXT,
    ingestion_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_stg_web_batch_date
    ON staging.stg_web_listings (batch_date);

CREATE INDEX IF NOT EXISTS idx_stg_survey_batch_date
    ON staging.stg_student_survey (batch_date);
