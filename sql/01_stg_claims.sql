-- 01_stg_claims.sql
-- One row per claim, typed and cleaned.
--   county_fips : first 5 characters of the census block-group GEOID if it is a
--                 county in the record's state; otherwise countyCode if that is;
--                 otherwise 'UNKNOWN'. Policies only carry censusGeoid, so using it
--                 first keeps both sides on the same geography for almost every
--                 record. The countyCode fallback has no policy-side equivalent
--                 (policies without a GEOID stay UNKNOWN); report.py prints its size.
--   paid_total  : building + contents + ICC paid. Blank amounts are claims
--                 closed without payment and count as 0.

CREATE OR REPLACE TABLE stg_claims AS
WITH typed AS (
    SELECT
        CAST(c.id AS BIGINT)                                   AS claim_id,
        c.state                                                AS state,
        substr(c.censusGeoid, 1, 5)                            AS geoid_county,
        c.countyCode                                           AS county_code,
        CAST(substr(c.dateOfLoss, 1, 10) AS DATE)              AS date_of_loss,
        CAST(c.yearOfLoss AS INTEGER)                          AS loss_year,
        upper(trim(c.ratedFloodZone))                          AS rated_zone,
        zone_group(c.ratedFloodZone)                           AS zone,
        CAST(c.occupancyType AS INTEGER)                       AS occupancy_type,
        CAST(c.primaryResidenceIndicator AS BOOLEAN)           AS primary_residence,
        CAST(c.policyCount AS INTEGER)                         AS policy_count,
        COALESCE(CAST(c.amountPaidOnBuildingClaim AS DECIMAL(14, 2)), 0)                  AS paid_building,
        COALESCE(CAST(c.amountPaidOnContentsClaim AS DECIMAL(14, 2)), 0)                  AS paid_contents,
        COALESCE(CAST(c.amountPaidOnIncreasedCostOfComplianceClaim AS DECIMAL(14, 2)), 0) AS paid_icc,
        CAST(c.buildingDamageAmount AS DECIMAL(14, 2))         AS building_damage,
        CAST(c.contentsDamageAmount AS DECIMAL(14, 2))         AS contents_damage,
        c.causeOfDamage                                        AS cause_of_damage,
        c.floodEvent                                           AS flood_event,
        c.eventDesignationNumber                               AS event_designation
    FROM raw_claims AS c
)
SELECT
    t.* EXCLUDE (geoid_county, county_code),
    CASE WHEN length(t.geoid_county) = 5 AND substr(t.geoid_county, 1, 2) = s.state_fips
              THEN t.geoid_county
         WHEN length(t.county_code) = 5 AND substr(t.county_code, 1, 2) = s.state_fips
              THEN t.county_code
         ELSE 'UNKNOWN' END                                    AS county_fips,
    CASE WHEN length(t.geoid_county) = 5 AND substr(t.geoid_county, 1, 2) = s.state_fips
              THEN 'censusGeoid'
         WHEN length(t.county_code) = 5 AND substr(t.county_code, 1, 2) = s.state_fips
              THEN 'countyCode'
         ELSE 'none' END                                       AS county_source,
    t.paid_building + t.paid_contents + t.paid_icc             AS paid_total
FROM typed AS t
LEFT JOIN dim_state AS s USING (state);
