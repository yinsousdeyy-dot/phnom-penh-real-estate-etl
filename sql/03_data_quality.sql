-- ============================================================================
-- 03_data_quality.sql
-- Automated Data Quality Assertions (4 Pillars + Zero-Sample + Zero-PII)
-- Raises an exception (halting Airflow DQ task) if any quality gate fails,
-- and records passed runs into dw.dq_audit_log (failed runs are logged in
-- a separate transaction by src/load/load_warehouse.py).
-- ============================================================================

CREATE TABLE IF NOT EXISTS dw.dq_audit_log (
    audit_id      BIGSERIAL PRIMARY KEY,
    checked_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status        VARCHAR(16) NOT NULL,
    total_rows    BIGINT NOT NULL DEFAULT 0,
    outlier_rows  BIGINT NOT NULL DEFAULT 0,
    message       TEXT NOT NULL
);

DO $$
DECLARE
    total_rows          BIGINT;
    outlier_rows        BIGINT;
    missing_critical    BIGINT;
    missing_pct         NUMERIC;
    dup_listing_keys    BIGINT;
    dup_hashes          BIGINT;
    invalid_rent_cnt    BIGINT;
    invalid_area_cnt    BIGINT;
    invalid_bed_cnt     BIGINT;
    invalid_khan_cnt    BIGINT;
    sample_row_cnt      BIGINT;
    pii_row_cnt         BIGINT;
    official_khans      TEXT[] := ARRAY[
        'Chamkar Mon', 'Daun Penh', 'Prampir Makara', 'Tuol Kouk',
        'Dangkao', 'Mean Chey', 'Russey Keo', 'Sen Sok',
        'Pou Senchey', 'Chroy Changvar', 'Prek Pnov', 'Chbar Ampov',
        'Boeng Keng Kang', 'Kamboul'
    ];
    pass_msg            TEXT;
BEGIN
    -- 1. Completeness Verification
    SELECT COUNT(*) INTO total_rows FROM dw.fact_rental_listings;
    IF total_rows = 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Completeness]: dw.fact_rental_listings is empty.';
    END IF;

    SELECT COUNT(*) INTO outlier_rows
    FROM dw.fact_rental_listings
    WHERE is_outlier IS TRUE;

    SELECT COUNT(*) INTO missing_critical
    FROM dw.fact_rental_listings
    WHERE monthly_rent_usd IS NULL OR location_key IS NULL OR area_sqm IS NULL;

    missing_pct := ROUND((missing_critical::NUMERIC / total_rows::NUMERIC) * 100.0, 2);
    IF missing_pct >= 1.0 THEN
        RAISE EXCEPTION '%', format('DQ FAILED [Completeness]: %s%% rows missing critical attributes (limit < 1%%).', missing_pct);
    END IF;

    -- 2. Uniqueness Verification
    SELECT COUNT(*) INTO dup_listing_keys FROM (
        SELECT listing_key
        FROM dw.fact_rental_listings
        GROUP BY listing_key
        HAVING COUNT(*) > 1
    ) d1;

    SELECT COUNT(*) INTO dup_hashes FROM (
        SELECT listing_hash
        FROM dw.fact_rental_listings
        GROUP BY listing_hash
        HAVING COUNT(*) > 1
    ) d2;

    IF dup_listing_keys > 0 OR dup_hashes > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Uniqueness]: duplicate listing_key=% or listing_hash=%.', dup_listing_keys, dup_hashes;
    END IF;

    -- 3. Validity Verification
    SELECT COUNT(*) INTO invalid_rent_cnt
    FROM dw.fact_rental_listings
    WHERE monthly_rent_usd < 30 OR monthly_rent_usd > 10000;

    SELECT COUNT(*) INTO invalid_area_cnt
    FROM dw.fact_rental_listings
    WHERE area_sqm < 10 OR area_sqm > 1500;

    SELECT COUNT(*) INTO invalid_bed_cnt
    FROM dw.fact_rental_listings
    WHERE bedrooms < 0;

    IF invalid_rent_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Validity]: % rows have monthly_rent_usd outside [$30, $10,000].', invalid_rent_cnt;
    END IF;

    IF invalid_area_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Validity]: % rows have area_sqm outside [10, 1500].', invalid_area_cnt;
    END IF;

    IF invalid_bed_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Validity]: % rows have negative bedrooms.', invalid_bed_cnt;
    END IF;

    -- 4. Consistency Verification (100% official 14 Phnom Penh Khans)
    SELECT COUNT(*) INTO invalid_khan_cnt
    FROM dw.fact_rental_listings f
    JOIN dw.dim_location l ON f.location_key = l.location_key
    WHERE NOT (l.district_khan = ANY(official_khans));

    IF invalid_khan_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Consistency]: % rows reference non-official Phnom Penh Khan names.', invalid_khan_cnt;
    END IF;

    -- 5. Zero Synthetic / Sample Data Assertion
    SELECT COUNT(*) INTO sample_row_cnt
    FROM dw.fact_rental_listings
    WHERE COALESCE(listing_title, '') ~* 'example\.kh|dummy_listing|synthetic_test'
       OR COALESCE(image_url, '') ~* 'example\.kh|example\.com';

    IF sample_row_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Authenticity]: % rows appear to contain synthetic/sample markers.', sample_row_cnt;
    END IF;

    -- 6. Zero PII Leakage Assertion (emails or Cambodian phone numbers)
    SELECT COUNT(*) INTO pii_row_cnt
    FROM dw.fact_rental_listings
    WHERE COALESCE(listing_title, '') ~* '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
       OR COALESCE(amenities_text, '') ~* '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
       OR COALESCE(listing_title, '') ~ '(?:\+?855[[:space:]-]?|0)(?:[0-9][[:space:]-]?){7,9}[0-9]'
       OR COALESCE(amenities_text, '') ~ '(?:\+?855[[:space:]-]?|0)(?:[0-9][[:space:]-]?){7,9}[0-9]';

    IF pii_row_cnt > 0 THEN
        RAISE EXCEPTION 'DQ FAILED [Privacy]: % rows contain potential email or phone number PII.', pii_row_cnt;
    END IF;

    pass_msg := format(
        'DQ PASSED: %s rows validated (%s outliers) across Completeness, Uniqueness, Validity, Consistency, Authenticity, and Privacy.',
        total_rows, outlier_rows
    );

    INSERT INTO dw.dq_audit_log (status, total_rows, outlier_rows, message)
    VALUES ('PASSED', total_rows, outlier_rows, pass_msg);

    RAISE NOTICE '%', pass_msg;
END $$;
