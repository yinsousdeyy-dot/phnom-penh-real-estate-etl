-- ============================================================================
-- 04_reporting_views.sql
-- Reporting Data Mart Layer (PostgreSQL mart schema)
-- Exposes 3 pre-aggregated materialized views for Streamlit & Power BI
-- via the read-only viz_reader account.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS mart;

DROP MATERIALIZED VIEW IF EXISTS mart.vw_district_rent_summary;
DROP MATERIALIZED VIEW IF EXISTS mart.vw_property_type_summary;
DROP MATERIALIZED VIEW IF EXISTS mart.vw_student_budget_vs_supply;

-- View 1: District-Level Rental Market Summary (Quartiles, IQR Bounds, Spatial & Benchmark Variance)
CREATE MATERIALIZED VIEW mart.vw_district_rent_summary AS
WITH stats AS (
    SELECT
        l.district_khan,
        l.urban_zone,
        l.distance_to_cadt_km,
        l.latitude,
        l.longitude,
        l.benchmark_median_usd,
        COUNT(*) AS total_listings,
        COUNT(*) FILTER (WHERE NOT f.is_outlier) AS typical_listings,
        COUNT(*) FILTER (WHERE f.is_outlier) AS outlier_listings,
        ROUND(AVG(f.monthly_rent_usd)::NUMERIC, 2) AS avg_monthly_rent_usd,
        ROUND(AVG(f.monthly_rent_capped)::NUMERIC, 2) AS avg_capped_rent_usd,
        ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS q1_rent_usd,
        ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS median_rent_usd,
        ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS q3_rent_usd,
        ROUND(AVG(f.price_per_sqm)::NUMERIC, 2) AS avg_price_per_sqm,
        ROUND(AVG(f.area_sqm)::NUMERIC, 2) AS avg_area_sqm
    FROM dw.fact_rental_listings f
    JOIN dw.dim_location l ON f.location_key = l.location_key
    GROUP BY
        l.district_khan,
        l.urban_zone,
        l.distance_to_cadt_km,
        l.latitude,
        l.longitude,
        l.benchmark_median_usd
)
SELECT
    district_khan,
    urban_zone,
    distance_to_cadt_km,
    latitude,
    longitude,
    benchmark_median_usd,
    total_listings,
    typical_listings,
    outlier_listings,
    avg_monthly_rent_usd,
    avg_capped_rent_usd,
    q1_rent_usd,
    median_rent_usd,
    q3_rent_usd,
    ROUND((q3_rent_usd - q1_rent_usd)::NUMERIC, 2) AS iqr_rent_usd,
    GREATEST(0, ROUND((q1_rent_usd - 1.5 * (q3_rent_usd - q1_rent_usd))::NUMERIC, 2)) AS iqr_lower_bound_usd,
    ROUND((q3_rent_usd + 1.5 * (q3_rent_usd - q1_rent_usd))::NUMERIC, 2) AS iqr_upper_bound_usd,
    ROUND((median_rent_usd - benchmark_median_usd)::NUMERIC, 2) AS price_deviation_vs_benchmark_usd,
    avg_price_per_sqm,
    avg_area_sqm
FROM stats
ORDER BY total_listings DESC, district_khan ASC;

CREATE UNIQUE INDEX idx_mart_district_rent_khan
    ON mart.vw_district_rent_summary (district_khan);

-- View 2: Property Type & Furnishing Breakdown by District
CREATE MATERIALIZED VIEW mart.vw_property_type_summary AS
SELECT
    l.district_khan,
    l.urban_zone,
    p.property_category,
    p.furnishing_status,
    f.affordability_tier,
    COUNT(*) AS listing_count,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS median_rent_usd,
    ROUND(AVG(f.monthly_rent_usd)::NUMERIC, 2) AS avg_rent_usd,
    ROUND(AVG(f.area_sqm)::NUMERIC, 2) AS avg_area_sqm,
    ROUND(AVG(f.price_per_sqm)::NUMERIC, 2) AS avg_price_per_sqm
FROM dw.fact_rental_listings f
JOIN dw.dim_location l ON f.location_key = l.location_key
JOIN dw.dim_property_type p ON f.property_type_key = p.property_type_key
GROUP BY
    l.district_khan,
    l.urban_zone,
    p.property_category,
    p.furnishing_status,
    f.affordability_tier
ORDER BY listing_count DESC, l.district_khan ASC;

CREATE UNIQUE INDEX idx_mart_property_type_combo
    ON mart.vw_property_type_summary (
        district_khan,
        urban_zone,
        property_category,
        furnishing_status,
        affordability_tier
    );

-- View 3: CADT Student Budget vs. Affordable Supply (<= 10 km from CADT, < $300/mo)
-- Works immediately on Secondary Web Scrape; seamlessly joins Primary Survey when added later.
CREATE MATERIALIZED VIEW mart.vw_student_budget_vs_supply AS
WITH student_demand AS (
    SELECT
        l.district_khan,
        l.distance_to_cadt_km,
        COUNT(*) AS student_responses,
        ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS median_student_budget_usd,
        ROUND(AVG(f.commute_minutes)::NUMERIC, 1) AS avg_commute_minutes,
        ROUND(AVG(f.satisfaction_rating)::NUMERIC, 2) AS avg_satisfaction_rating
    FROM dw.fact_rental_listings f
    JOIN dw.dim_location l ON f.location_key = l.location_key
    JOIN dw.dim_source s ON f.source_key = s.source_key
    WHERE s.source_type = 'Primary Survey'
    GROUP BY l.district_khan, l.distance_to_cadt_km
),
affordable_supply AS (
    SELECT
        l.district_khan,
        l.distance_to_cadt_km,
        COUNT(*) AS affordable_listings_under_300,
        ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY f.monthly_rent_usd)::NUMERIC, 2) AS median_affordable_rent_usd,
        ROUND(AVG(f.price_per_sqm)::NUMERIC, 2) AS avg_affordable_price_per_sqm
    FROM dw.fact_rental_listings f
    JOIN dw.dim_location l ON f.location_key = l.location_key
    JOIN dw.dim_source s ON f.source_key = s.source_key
    WHERE s.source_type = 'Secondary Web Scrape'
      AND l.distance_to_cadt_km <= 10.0
      AND f.monthly_rent_usd < 300.0
    GROUP BY l.district_khan, l.distance_to_cadt_km
)
SELECT
    COALESCE(d.district_khan, a.district_khan) AS district_khan,
    COALESCE(d.distance_to_cadt_km, a.distance_to_cadt_km) AS distance_to_cadt_km,
    COALESCE(d.student_responses, 0) AS student_responses,
    d.median_student_budget_usd,
    d.avg_commute_minutes,
    d.avg_satisfaction_rating,
    COALESCE(a.affordable_listings_under_300, 0) AS affordable_listings_under_300,
    a.median_affordable_rent_usd,
    a.avg_affordable_price_per_sqm,
    CASE
        WHEN d.median_student_budget_usd IS NOT NULL AND a.median_affordable_rent_usd IS NOT NULL
            THEN ROUND((d.median_student_budget_usd - a.median_affordable_rent_usd)::NUMERIC, 2)
        ELSE NULL
    END AS budget_surplus_or_gap_usd
FROM student_demand d
FULL OUTER JOIN affordable_supply a
    ON d.district_khan = a.district_khan
ORDER BY distance_to_cadt_km ASC, district_khan ASC;

CREATE UNIQUE INDEX idx_mart_student_budget_khan
    ON mart.vw_student_budget_vs_supply (district_khan);

-- Standard read-only views so viz_reader can power Streamlit, SDA & Power BI
-- strictly via mart.* without ever being granted access to staging.* or dw.*
CREATE OR REPLACE VIEW mart.vw_rental_listings AS
SELECT
    f.listing_key,
    f.listing_hash,
    l.district_khan,
    l.urban_zone,
    l.distance_to_cadt_km,
    l.latitude,
    l.longitude,
    l.benchmark_median_usd,
    p.property_category AS property_type,
    p.furnishing_status,
    d.full_date AS listing_date,
    d.day_of_week,
    d.month_name,
    d.quarter,
    d.year,
    s.source_name,
    s.source_type,
    f.monthly_rent_usd,
    f.monthly_rent_capped,
    f.area_sqm,
    f.price_per_sqm,
    f.bedrooms,
    f.is_outlier,
    f.z_score,
    f.affordability_tier,
    f.listing_title,
    f.image_url,
    f.amenities_text,
    f.has_wifi,
    f.has_aircon,
    f.has_parking,
    f.has_security,
    f.commute_minutes,
    f.satisfaction_rating
FROM dw.fact_rental_listings f
JOIN dw.dim_location l ON f.location_key = l.location_key
JOIN dw.dim_property_type p ON f.property_type_key = p.property_type_key
JOIN dw.dim_date d ON f.date_key = d.date_key
JOIN dw.dim_source s ON f.source_key = s.source_key;

CREATE OR REPLACE VIEW mart.vw_dim_location AS
SELECT * FROM dw.dim_location;

CREATE OR REPLACE VIEW mart.vw_dim_property_type AS
SELECT * FROM dw.dim_property_type;

CREATE OR REPLACE VIEW mart.vw_dim_date AS
SELECT * FROM dw.dim_date;

CREATE OR REPLACE VIEW mart.vw_dim_source AS
SELECT * FROM dw.dim_source;

-- Transfer mart view ownership to etl_writer (when role exists) so
-- Airflow ETL tasks can run REFRESH MATERIALIZED VIEW CONCURRENTLY and recreate views.
-- (In PostgreSQL, regular views execute with owner privileges, so viz_reader can
-- query mart.* while remaining blocked from staging.* and dw.*.)
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'etl_writer') THEN
        ALTER MATERIALIZED VIEW mart.vw_district_rent_summary OWNER TO etl_writer;
        ALTER MATERIALIZED VIEW mart.vw_property_type_summary OWNER TO etl_writer;
        ALTER MATERIALIZED VIEW mart.vw_student_budget_vs_supply OWNER TO etl_writer;
        ALTER VIEW mart.vw_rental_listings OWNER TO etl_writer;
        ALTER VIEW mart.vw_dim_location OWNER TO etl_writer;
        ALTER VIEW mart.vw_dim_property_type OWNER TO etl_writer;
        ALTER VIEW mart.vw_dim_date OWNER TO etl_writer;
        ALTER VIEW mart.vw_dim_source OWNER TO etl_writer;
    END IF;
END $$;

-- Ensure viz_reader has read-only access to all Data Mart views ONLY
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'viz_reader') THEN
        GRANT USAGE ON SCHEMA mart TO viz_reader;
        GRANT SELECT ON mart.vw_district_rent_summary TO viz_reader;
        GRANT SELECT ON mart.vw_property_type_summary TO viz_reader;
        GRANT SELECT ON mart.vw_student_budget_vs_supply TO viz_reader;
        GRANT SELECT ON mart.vw_rental_listings TO viz_reader;
        GRANT SELECT ON mart.vw_dim_location TO viz_reader;
        GRANT SELECT ON mart.vw_dim_property_type TO viz_reader;
        GRANT SELECT ON mart.vw_dim_date TO viz_reader;
        GRANT SELECT ON mart.vw_dim_source TO viz_reader;
        GRANT SELECT ON ALL TABLES IN SCHEMA mart TO viz_reader;
    END IF;
END $$;
