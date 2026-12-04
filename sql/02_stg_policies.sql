-- 02_stg_policies.sql
-- One row per policy record (one policy term), typed and cleaned.
-- The policies file has no countyCode field, so county comes only from the
-- first 5 characters of censusGeoid.
-- premium = totalInsurancePremiumOfThePolicy: the premium for the term,
-- excluding the federal policy fee, HFIAA surcharge and reserve fund
-- assessment (those are added in policyCost). Negative values are refunds.

CREATE OR REPLACE TABLE stg_policies AS
WITH typed AS (
    SELECT
        CAST(p.id AS BIGINT)                                   AS policy_record_id,
        p.propertyState                                        AS state,
        substr(p.censusGeoid, 1, 5)                            AS raw_county_fips,
        upper(trim(p.ratedFloodZone))                          AS rated_zone,
        zone_group(p.ratedFloodZone)                           AS zone,
        CAST(p.occupancyType AS INTEGER)                       AS occupancy_type,
        CAST(p.primaryResidenceIndicator AS BOOLEAN)           AS primary_residence,
        CAST(substr(p.policyEffectiveDate, 1, 10) AS DATE)     AS eff_date,
        CAST(substr(p.policyTerminationDate, 1, 10) AS DATE)   AS term_date,
        CAST(substr(p.cancellationDateOfFloodPolicy, 1, 10) AS DATE) AS cancel_date,
        CAST(p.policyTermIndicator AS INTEGER)                 AS term_years,
        CAST(p.policyCount AS INTEGER)                         AS policy_count,
        -- money as DECIMAL: casting '1234.56' to an integer would silently round
        CAST(p.totalInsurancePremiumOfThePolicy AS DECIMAL(14, 2)) AS premium,
        CAST(p.policyCost AS DECIMAL(14, 2))                   AS policy_cost,
        CAST(p.fullRiskPremium AS DECIMAL(14, 2))              AS full_risk_premium,
        CAST(p.totalBuildingInsuranceCoverage AS DECIMAL(14, 2)) AS building_coverage,
        CAST(p.totalContentsInsuranceCoverage AS DECIMAL(14, 2)) AS contents_coverage
    FROM raw_policies AS p
)
SELECT
    t.* EXCLUDE (raw_county_fips),
    CASE WHEN substr(t.raw_county_fips, 1, 2) = s.state_fips
              AND length(t.raw_county_fips) = 5
         THEN t.raw_county_fips ELSE 'UNKNOWN' END             AS county_fips
FROM typed AS t
LEFT JOIN dim_state AS s USING (state);
