-- ============================================================================
-- 02_init_warehouse.sql
-- OLAP Star Schema Data Warehouse (PostgreSQL dw schema)
-- Central Fact Table: dw.fact_rental_listings
-- Dimension Tables  : dw.dim_location, dw.dim_property_type,
--                     dw.dim_date, dw.dim_source
-- Includes B-tree indexes on all Foreign Keys and primary filter columns.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS dw;

-- Dimension 1: Phnom Penh Administrative Khans (with spatial & benchmark attributes)
CREATE TABLE IF NOT EXISTS dw.dim_location (
    location_key         SERIAL PRIMARY KEY,
    district_khan        VARCHAR(64) NOT NULL UNIQUE,
    urban_zone           VARCHAR(32) NOT NULL,
    distance_to_cadt_km  NUMERIC(6, 2) NOT NULL,
    latitude             NUMERIC(9, 6) NOT NULL,
    longitude            NUMERIC(9, 6) NOT NULL,
    benchmark_median_usd NUMERIC(10, 2) NOT NULL
);

-- Dimension 2: Property Category & Furnishing Status
CREATE TABLE IF NOT EXISTS dw.dim_property_type (
    property_type_key   SERIAL PRIMARY KEY,
    property_category   VARCHAR(64) NOT NULL,
    furnishing_status   VARCHAR(32) NOT NULL,
    CONSTRAINT uq_dim_property_type UNIQUE (property_category, furnishing_status)
);

-- Dimension 3: Calendar Date Dimension
CREATE TABLE IF NOT EXISTS dw.dim_date (
    date_key            INTEGER PRIMARY KEY,  -- Format: YYYYMMDD
    full_date           DATE NOT NULL UNIQUE,
    day_of_week         VARCHAR(16) NOT NULL,
    month_name          VARCHAR(16) NOT NULL,
    quarter             VARCHAR(8) NOT NULL,
    year                INTEGER NOT NULL
);

-- Dimension 4: Data Source & Provenance
CREATE TABLE IF NOT EXISTS dw.dim_source (
    source_key          SERIAL PRIMARY KEY,
    source_name         VARCHAR(64) NOT NULL UNIQUE,
    source_type         VARCHAR(32) NOT NULL  -- 'Secondary Web Scrape' | 'Primary Survey'
);

-- Central Fact Table: Rental Listings
CREATE TABLE IF NOT EXISTS dw.fact_rental_listings (
    listing_key         BIGSERIAL PRIMARY KEY,
    listing_hash        CHAR(64) NOT NULL UNIQUE,
    location_key        INTEGER NOT NULL REFERENCES dw.dim_location(location_key),
    property_type_key   INTEGER NOT NULL REFERENCES dw.dim_property_type(property_type_key),
    date_key            INTEGER NOT NULL REFERENCES dw.dim_date(date_key),
    source_key          INTEGER NOT NULL REFERENCES dw.dim_source(source_key),
    monthly_rent_usd    NUMERIC(10, 2) NOT NULL,
    monthly_rent_capped NUMERIC(10, 2) NOT NULL,
    area_sqm            NUMERIC(10, 2) NOT NULL,
    price_per_sqm       NUMERIC(10, 2) NOT NULL,
    bedrooms            INTEGER NOT NULL CHECK (bedrooms >= 0),
    is_outlier          BOOLEAN NOT NULL DEFAULT FALSE,
    z_score             NUMERIC(8, 4),
    affordability_tier  VARCHAR(32) NOT NULL,
    listing_title       TEXT,
    image_url           TEXT,
    amenities_text      TEXT,
    has_wifi            BOOLEAN NOT NULL DEFAULT FALSE,
    has_aircon          BOOLEAN NOT NULL DEFAULT FALSE,
    has_parking         BOOLEAN NOT NULL DEFAULT FALSE,
    has_security        BOOLEAN NOT NULL DEFAULT FALSE,
    commute_minutes     NUMERIC(6, 2),
    satisfaction_rating SMALLINT CHECK (satisfaction_rating IS NULL OR satisfaction_rating BETWEEN 1 AND 5),
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- B-tree Indexes on Foreign Keys & Analytical Filter Columns
CREATE INDEX IF NOT EXISTS idx_fact_location_key
    ON dw.fact_rental_listings (location_key);

CREATE INDEX IF NOT EXISTS idx_fact_property_type_key
    ON dw.fact_rental_listings (property_type_key);

CREATE INDEX IF NOT EXISTS idx_fact_date_key
    ON dw.fact_rental_listings (date_key);

CREATE INDEX IF NOT EXISTS idx_fact_source_key
    ON dw.fact_rental_listings (source_key);

CREATE INDEX IF NOT EXISTS idx_fact_affordability_tier
    ON dw.fact_rental_listings (affordability_tier);

CREATE INDEX IF NOT EXISTS idx_dim_location_khan
    ON dw.dim_location (district_khan);

CREATE INDEX IF NOT EXISTS idx_dim_property_category
    ON dw.dim_property_type (property_category);

-- Seed the 14 Official Administrative Khans of Phnom Penh
INSERT INTO dw.dim_location (
    district_khan, urban_zone, distance_to_cadt_km, latitude, longitude, benchmark_median_usd
)
VALUES
    ('Chamkar Mon',     'Inner City',    12.50, 11.544900, 104.925600, 750.00),
    ('Daun Penh',       'Inner City',     9.50, 11.573000, 104.923000, 700.00),
    ('Prampir Makara',  'Inner City',    10.50, 11.562500, 104.912000, 550.00),
    ('Tuol Kouk',       'Inner City',    10.00, 11.576100, 104.896500, 550.00),
    ('Dangkao',         'Outer Suburb',  21.00, 11.492200, 104.882500, 280.00),
    ('Mean Chey',       'Outer Suburb',  16.50, 11.522200, 104.908000, 380.00),
    ('Russey Keo',      'Northern Hub',   5.50, 11.619500, 104.904200, 320.00),
    ('Sen Sok',         'Outer Suburb',  12.00, 11.591200, 104.868100, 420.00),
    ('Pou Senchey',     'Outer Suburb',  19.50, 11.556400, 104.823900, 260.00),
    ('Chroy Changvar',  'Campus Zone',    2.50, 11.616700, 104.935000, 380.00),
    ('Prek Pnov',       'Outer Suburb',  11.00, 11.662500, 104.855000, 240.00),
    ('Chbar Ampov',     'Outer Suburb',  16.00, 11.528400, 104.956700, 500.00),
    ('Boeng Keng Kang', 'Inner City',    12.00, 11.550400, 104.923200, 850.00),
    ('Kamboul',         'Outer Suburb',  25.00, 11.526000, 104.769000, 220.00)
ON CONFLICT (district_khan) DO UPDATE
SET urban_zone           = EXCLUDED.urban_zone,
    distance_to_cadt_km  = EXCLUDED.distance_to_cadt_km,
    latitude             = EXCLUDED.latitude,
    longitude            = EXCLUDED.longitude,
    benchmark_median_usd = EXCLUDED.benchmark_median_usd;
