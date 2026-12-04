-- 06_mart_county_gap.sql
-- One row per county: how much the NFIP has lost there, how many residential
-- structures have no NFIP policy, and the resulting priority. This is the
-- decision table.

-- FEMA's county penetration file. The SFHA-only rate is kept only where its
-- inputs are usable. In many counties the file reports SFHA contracts but zero
-- SFHA structures (33 of New York's 62 in the August 2026 file, including all
-- five NYC boroughs), and in some the SFHA "rate" is above 100%. The
-- county-wide rate has neither problem, so it is the one used for decisions.
-- (pipeline/report.py prints the current counts.)
CREATE OR REPLACE TABLE stg_penetration AS
SELECT
    fipsCode                                         AS county_fips,
    state                                            AS state_name,
    county                                           AS county_name,
    CAST(resPenetrationRate AS DOUBLE)               AS res_penetration_rate,
    CAST(resContractsInForce AS INTEGER)             AS res_contracts_in_force,
    CAST(totalResStructures AS INTEGER)              AS total_res_structures,
    CAST(resContractsInForceSfha AS INTEGER)         AS res_contracts_in_force_sfha,
    CAST(totalResStructuresSfha AS INTEGER)          AS total_res_structures_sfha,
    CAST(resPenetrationRateSfha AS DOUBLE)           AS res_penetration_rate_sfha_raw,
    CASE WHEN CAST(totalResStructuresSfha AS INTEGER) > 0
          AND CAST(resPenetrationRateSfha AS DOUBLE) <= 1
         THEN CAST(resPenetrationRateSfha AS DOUBLE) END AS res_penetration_rate_sfha,
    CAST(substr(asOfDate, 1, 10) AS DATE)            AS penetration_as_of
FROM raw_penetration
WHERE fipsCode IS NOT NULL;

-- Statewide yardsticks for the pulled states.
CREATE OR REPLACE VIEW v_state_benchmarks AS
WITH pen AS (
    SELECT s.state,
           sum(p.res_contracts_in_force) / sum(p.total_res_structures) AS state_penetration_rate
    FROM stg_penetration AS p
    JOIN dim_state AS s ON substr(p.county_fips, 1, 2) = s.state_fips
    WHERE s.state IN (SELECT DISTINCT state FROM mart_loss_ratio)
    GROUP BY s.state
),
loss AS (
    SELECT state,
           sum(paid_total) / sum(earned_premium)        AS state_loss_ratio,
           1000.0 * sum(n_claims) / sum(contract_years) AS state_claims_per_1000_contract_years
    FROM mart_loss_ratio
    WHERE county_fips = 'ALL' AND zone = 'ALL'
    GROUP BY state
),
outside AS (
    SELECT state,
           sum(paid_total) FILTER (WHERE zone = 'X') / sum(paid_total) AS state_share_paid_outside_sfha,
           sum(paid_total) FILTER (WHERE zone = 'X')
             / sum(earned_premium) FILTER (WHERE zone = 'X')             AS state_loss_ratio_outside_sfha,
           sum(paid_total) FILTER (WHERE zone IN ('A', 'V'))
             / sum(earned_premium) FILTER (WHERE zone IN ('A', 'V'))     AS state_loss_ratio_sfha
    FROM mart_loss_ratio
    WHERE county_fips = 'ALL' AND zone <> 'ALL'
    GROUP BY state
)
SELECT * FROM loss JOIN pen USING (state) JOIN outside USING (state);

CREATE OR REPLACE TABLE mart_county_gap AS
WITH county_years AS (
    SELECT *,
           row_number() OVER (PARTITION BY state, county_fips
                              ORDER BY paid_total DESC, year) AS paid_rank
    FROM mart_loss_ratio
    WHERE zone = 'ALL' AND county_fips NOT IN ('ALL', 'UNKNOWN')
),
full_period AS (
    SELECT
        state, county_fips,
        sum(earned_premium)  AS earned_premium,
        sum(paid_total)      AS paid_total,
        sum(contract_years)  AS contract_years,
        sum(policy_years)    AS policy_years,
        sum(n_claims)        AS n_claims,
        -- the single worst year, picked once so its year, paid and premium agree
        max(year)           FILTER (WHERE paid_rank = 1) AS worst_year,
        max(paid_total)     FILTER (WHERE paid_rank = 1) AS worst_year_paid,
        max(earned_premium) FILTER (WHERE paid_rank = 1) AS worst_year_earned
    FROM county_years
    GROUP BY ALL
),
by_zone AS (
    SELECT state, county_fips,
           sum(paid_total) FILTER (WHERE zone = 'X')                       AS paid_outside_sfha,
           sum(n_claims)   FILTER (WHERE zone = 'X')                       AS n_claims_outside_sfha,
           sum(paid_total) FILTER (WHERE zone = 'X')
             / NULLIF(sum(earned_premium) FILTER (WHERE zone = 'X'), 0)    AS loss_ratio_outside_sfha,
           sum(paid_total) FILTER (WHERE zone IN ('A', 'V'))
             / NULLIF(sum(earned_premium) FILTER (WHERE zone IN ('A', 'V')), 0) AS loss_ratio_sfha
    FROM mart_loss_ratio
    WHERE zone <> 'ALL' AND county_fips NOT IN ('ALL', 'UNKNOWN')
    GROUP BY ALL
),
latest AS (
    SELECT state, county_fips, loss_ratio_5y, shortfall_5y, earned_premium_5y, paid_5y,
           is_credible AS is_credible_5y, rank_loss_ratio_5y, rank_shortfall_5y,
           n_ranked_counties
    FROM mart_county_rank
    WHERE year = {end_year}
),
trend AS (
    SELECT state, county_fips,
           max(contract_years) FILTER (WHERE year = {end_year})     AS contract_years_last,
           max(contract_years) FILTER (WHERE year = {end_year} - 5) AS contract_years_5y_earlier,
           max(policy_years)   FILTER (WHERE year = {end_year})     AS policy_years_last,
           max(policy_years)   FILTER (WHERE year = {end_year} - 5) AS policy_years_5y_earlier
    FROM mart_loss_ratio
    WHERE zone = 'ALL' AND county_fips NOT IN ('ALL', 'UNKNOWN')
    GROUP BY ALL
),
full_risk AS (
    -- Policies starting in the last full year: premium charged vs FEMA's own
    -- full-risk premium (same premium-only basis: equal on 35% of NY 2025 policies).
    SELECT state, county_fips,
           sum(premium)                                     AS premium_charged_last_year,
           sum(full_risk_premium)                           AS full_risk_premium_last_year,
           count(*) FILTER (WHERE premium < full_risk_premium) / count(*)
                                                            AS share_policies_below_full_risk
    FROM stg_policy_terms
    WHERE year(eff_date) = {end_year} AND full_risk_premium > 0 AND cover_end > eff_date
    GROUP BY ALL
),
joined AS (
    SELECT
        f.state,
        f.county_fips,
        p.county_name,
        f.earned_premium                                    AS earned_premium_full,
        f.paid_total                                        AS paid_full,
        f.paid_total / NULLIF(f.earned_premium, 0)          AS loss_ratio_full,
        f.paid_total - f.earned_premium                     AS shortfall_full,
        -- credible for the decision: average earned premium of at least
        -- {min_earned_premium_per_year} a year over the same window as the loss ratio
        f.earned_premium >= {min_earned_premium_per_year} * ({end_year} - {start_year} + 1)
                                                            AS is_credible,
        f.worst_year,
        f.worst_year_paid / NULLIF(f.paid_total, 0)         AS share_paid_in_worst_year,
        (f.paid_total - f.worst_year_paid)
            / NULLIF(f.earned_premium - f.worst_year_earned, 0) AS loss_ratio_ex_worst_year,
        f.contract_years                                    AS contract_years_full,
        f.policy_years                                      AS policy_years_full,
        f.n_claims                                          AS n_claims_full,
        1000.0 * f.n_claims / NULLIF(f.contract_years, 0)   AS claims_per_1000_contract_years,
        z.loss_ratio_sfha,
        z.loss_ratio_outside_sfha,
        COALESCE(z.paid_outside_sfha, 0) / NULLIF(f.paid_total, 0)     AS share_paid_outside_sfha,
        COALESCE(z.n_claims_outside_sfha, 0) / NULLIF(f.n_claims, 0)   AS share_claims_outside_sfha,
        l.loss_ratio_5y, l.shortfall_5y, l.earned_premium_5y, l.paid_5y,
        COALESCE(l.is_credible_5y, false)                   AS is_credible_5y,
        l.rank_loss_ratio_5y, l.rank_shortfall_5y, l.n_ranked_counties,
        t.contract_years_last / NULLIF(t.contract_years_5y_earlier, 0) - 1 AS contract_years_change_5y,
        t.policy_years_last / NULLIF(t.policy_years_5y_earlier, 0) - 1     AS policy_years_change_5y,
        r.premium_charged_last_year,
        r.full_risk_premium_last_year,
        r.premium_charged_last_year / NULLIF(r.full_risk_premium_last_year, 0) AS charged_to_full_risk,
        r.share_policies_below_full_risk,
        p.res_penetration_rate,
        p.res_penetration_rate_sfha,
        p.res_contracts_in_force,
        p.total_res_structures,
        -- residential structures minus NFIP residential contracts: approximate,
        -- since one contract can cover a multi-unit building and private flood
        -- policies are not counted
        GREATEST(p.total_res_structures - p.res_contracts_in_force, 0) AS res_structures_without_nfip,
        p.penetration_as_of
    FROM full_period AS f
    LEFT JOIN by_zone         AS z USING (state, county_fips)
    LEFT JOIN latest          AS l USING (state, county_fips)
    LEFT JOIN trend           AS t USING (state, county_fips)
    LEFT JOIN full_risk       AS r USING (state, county_fips)
    LEFT JOIN stg_penetration AS p USING (county_fips)
)
SELECT
    j.*,
    -- The decision rule (reasoning in the README, "Method" step 9):
    --   credible   = see is_credible above (same window as the loss ratio)
    --   lost money = loss ratio over the window above 100%: claims alone exceeded premium
    --   large gap  = at least {min_uninsured_structures} residential structures without NFIP
    priority_tier(j.is_credible, j.loss_ratio_full, j.res_structures_without_nfip,
                  j.claims_per_1000_contract_years, b.state_claims_per_1000_contract_years,
                  {min_uninsured_structures}) AS priority,
    RANK() OVER (PARTITION BY j.state ORDER BY j.shortfall_full DESC)
        AS rank_dollars_lost_full,
    RANK() OVER (PARTITION BY j.state ORDER BY j.res_penetration_rate ASC NULLS LAST)
        AS rank_lowest_penetration,
    RANK() OVER (PARTITION BY j.state ORDER BY j.res_structures_without_nfip DESC NULLS LAST)
        AS rank_structures_without_nfip,
    RANK() OVER (PARTITION BY j.state ORDER BY j.paid_full DESC)
        AS rank_paid_full
FROM joined AS j
LEFT JOIN v_state_benchmarks AS b USING (state);
