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

-- Ensure viz_reader has read-only access to all Data Mart views
GRANT USAGE ON SCHEMA mart TO viz_reader;
GRANT SELECT ON mart.vw_district_rent_summary TO viz_reader;
GRANT SELECT ON mart.vw_property_type_summary TO viz_reader;
GRANT SELECT ON mart.vw_student_budget_vs_supply TO viz_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO viz_reader;
