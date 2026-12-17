-- ============================================================================
-- 05_hive_datalake.hql
-- Apache Hive Data Lake Schema over Hadoop HDFS (/phnom_penh)
-- Exposes Bronze (raw), Silver (cleaned), and Gold (YARN MapReduce) layers
-- for HiveQL analytics on Ubuntu Server.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS phnom_penh_lake
COMMENT 'Phnom Penh Real Estate Data Lake (Bronze / Silver / Gold on HDFS)';

-- 1. Bronze Layer: Untouched Raw Web Listings on HDFS
CREATE EXTERNAL TABLE IF NOT EXISTS phnom_penh_lake.bronze_web_listings (
    data_source        STRING,
    source_portal      STRING,
    raw_title          STRING,
    raw_price          STRING,
    raw_location       STRING,
    raw_property_type  STRING,
    raw_bedrooms       STRING,
    raw_area_sqm       STRING,
    raw_furnishing     STRING,
    raw_listing_date   STRING,
    raw_amenities      STRING,
    raw_extra_contact  STRING,
    image_url          STRING
)
PARTITIONED BY (dt STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES (
    "separatorChar" = ",",
    "quoteChar"     = "\"",
    "escapeChar"    = "\\"
)
STORED AS TEXTFILE
LOCATION '/phnom_penh/bronze/web'
TBLPROPERTIES ("skip.header.line.count" = "1");

-- 2. Silver Layer: Cleaned, Standardized & Outlier-Tagged Rental Listings on HDFS
CREATE EXTERNAL TABLE IF NOT EXISTS phnom_penh_lake.silver_rental_listings (
    data_source          STRING,
    source_name          STRING,
    source_type          STRING,
    district_khan        STRING,
    property_type        STRING,
    monthly_rent_usd     STRING,
    area_sqm             STRING,
    bedrooms             STRING,
    furnishing_status    STRING,
    listing_date         STRING,
    listing_title        STRING,
    image_url            STRING,
    amenities_text       STRING,
    commute_minutes      STRING,
    satisfaction_rating  STRING,
    z_score              STRING,
    is_outlier           STRING,
    monthly_rent_capped  STRING,
    price_per_sqm        STRING,
    affordability_tier   STRING,
    has_wifi             STRING,
    has_aircon           STRING,
    has_parking          STRING,
    has_security         STRING,
    urban_zone           STRING,
    distance_to_cadt_km  STRING,
    latitude             STRING,
    longitude            STRING,
    benchmark_median_usd STRING,
    listing_hash         STRING
)
PARTITIONED BY (dt STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES (
    "separatorChar" = ",",
    "quoteChar"     = "\"",
    "escapeChar"    = "\\"
)
STORED AS TEXTFILE
LOCATION '/phnom_penh/silver'
TBLPROPERTIES ("skip.header.line.count" = "1");

-- 3. Gold Layer: YARN MapReduce Output Table on HDFS
CREATE EXTERNAL TABLE IF NOT EXISTS phnom_penh_lake.gold_yarn_district_summary (
    district_khan           STRING,
    total_listings          INT,
    typical_listings        INT,
    outlier_listings        INT,
    avg_monthly_rent_usd    DOUBLE,
    median_monthly_rent_usd DOUBLE,
    avg_area_sqm            DOUBLE,
    avg_price_per_sqm       DOUBLE
)
PARTITIONED BY (dt STRING)
ROW FORMAT DELIMITED
FIELDS TERMINATED BY ','
STORED AS TEXTFILE
LOCATION '/phnom_penh/gold/yarn_district_summary';

-- 4. Analytical Hive View over Silver Layer (casts OpenCSVSerde strings safely)
CREATE OR REPLACE VIEW phnom_penh_lake.vw_hive_district_rent_summary AS
SELECT
    dt,
    district_khan,
    urban_zone,
    COUNT(*) AS total_listings,
    SUM(CASE WHEN LOWER(is_outlier) = 'true' THEN 1 ELSE 0 END) AS outlier_listings,
    ROUND(AVG(CAST(monthly_rent_usd AS DOUBLE)), 2) AS avg_monthly_rent_usd,
    ROUND(PERCENTILE_APPROX(CAST(monthly_rent_usd AS DOUBLE), 0.5), 2) AS approx_median_rent_usd,
    ROUND(AVG(CAST(area_sqm AS DOUBLE)), 2) AS avg_area_sqm,
    ROUND(AVG(CAST(price_per_sqm AS DOUBLE)), 2) AS avg_price_per_sqm
FROM phnom_penh_lake.silver_rental_listings
WHERE district_khan IS NOT NULL AND district_khan <> ''
GROUP BY dt, district_khan, urban_zone;
