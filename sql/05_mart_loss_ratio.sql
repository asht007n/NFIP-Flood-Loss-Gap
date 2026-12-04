-- 05_mart_loss_ratio.sql
-- The core table: one row per state x county x zone x year, plus roll-ups.
--   county_fips = 'ALL' -> state total;  zone = 'ALL' -> all zones combined.
--
-- Joining claims to premium happens HERE, at the aggregate level. The two
-- redacted files share no policy key (each has only its own record id), so the
-- only valid join is on the dimensions both files carry: state, county, zone,
-- year.
--
-- Three details that matter for correctness:
--   1. A full year spine (every key x every year) is built before the window
--      functions run, so a year with no claims counts as zero instead of being
--      skipped. Without it, ROWS BETWEEN 4 PRECEDING would reach back more
--      than five calendar years.
--   2. The 5-year loss ratio is a ratio of sums, sum(paid) / sum(earned), not an
--      average of yearly ratios. One catastrophe year should weigh by dollars.
--   3. Rolling values are only reported when the window holds 5 full years.

CREATE OR REPLACE TABLE mart_loss_ratio AS
WITH base AS (
    SELECT state, county_fips, zone, year,
           earned_premium, written_premium, contract_years, policy_years, n_policy_terms_started
    FROM fct_premium
    UNION ALL BY NAME
    SELECT state, county_fips, zone, year,
           n_claims, n_paid_claims, paid_building, paid_contents, paid_icc, paid_total
    FROM fct_claims
),
rolled AS (
    SELECT
        state,
        CASE WHEN grouping(county_fips) = 1 THEN 'ALL' ELSE county_fips END AS county_fips,
        CASE WHEN grouping(zone) = 1        THEN 'ALL' ELSE zone        END AS zone,
        year,
        sum(earned_premium)          AS earned_premium,
        sum(written_premium)         AS written_premium,
        sum(contract_years)          AS contract_years,
        sum(policy_years)            AS policy_years,
        sum(n_policy_terms_started)  AS n_policy_terms_started,
        sum(n_claims)                AS n_claims,
        sum(n_paid_claims)           AS n_paid_claims,
        sum(paid_building)           AS paid_building,
        sum(paid_contents)           AS paid_contents,
        sum(paid_icc)                AS paid_icc,
        sum(paid_total)              AS paid_total
    FROM base
    WHERE year BETWEEN {start_year} AND {end_year}
    GROUP BY GROUPING SETS (
        (state, county_fips, zone, year),
        (state, county_fips, year),
        (state, zone, year),
        (state, year)
    )
),
spine AS (
    SELECT k.state, k.county_fips, k.zone, CAST(y.range AS INTEGER) AS year
    FROM (SELECT DISTINCT state, county_fips, zone FROM rolled) AS k
    CROSS JOIN range({start_year}, {end_year} + 1) AS y
),
filled AS (
    SELECT
        s.state, s.county_fips, s.zone, s.year,
        COALESCE(r.earned_premium, 0)          AS earned_premium,
        COALESCE(r.written_premium, 0)         AS written_premium,
        COALESCE(r.contract_years, 0)          AS contract_years,
        COALESCE(r.policy_years, 0)            AS policy_years,
        COALESCE(r.n_policy_terms_started, 0)  AS n_policy_terms_started,
        COALESCE(r.n_claims, 0)                AS n_claims,
        COALESCE(r.n_paid_claims, 0)           AS n_paid_claims,
        COALESCE(r.paid_building, 0)           AS paid_building,
        COALESCE(r.paid_contents, 0)           AS paid_contents,
        COALESCE(r.paid_icc, 0)                AS paid_icc,
        COALESCE(r.paid_total, 0)              AS paid_total
    FROM spine AS s
    LEFT JOIN rolled AS r USING (state, county_fips, zone, year)
),
windowed AS (
    SELECT
        f.*,
        sum(paid_total)     OVER w5 AS paid_5y,
        sum(earned_premium) OVER w5 AS earned_premium_5y,
        sum(policy_years)   OVER w5 AS policy_years_5y,
        sum(n_claims)       OVER w5 AS n_claims_5y,
        count(*)            OVER w5 AS n_years_in_window,
        lag(earned_premium) OVER w  AS earned_premium_prev,
        lag(contract_years) OVER w  AS contract_years_prev,
        lag(policy_years)   OVER w  AS policy_years_prev
    FROM filled AS f
    WINDOW
        w  AS (PARTITION BY state, county_fips, zone ORDER BY year),
        w5 AS (PARTITION BY state, county_fips, zone ORDER BY year
               ROWS BETWEEN 4 PRECEDING AND CURRENT ROW)
)
SELECT
    w.* EXCLUDE (paid_5y, earned_premium_5y, policy_years_5y, n_claims_5y,
                 earned_premium_prev, contract_years_prev, policy_years_prev),
    paid_total / NULLIF(earned_premium, 0)                         AS loss_ratio,
    CASE WHEN n_years_in_window = 5 THEN paid_5y           END     AS paid_5y,
    CASE WHEN n_years_in_window = 5 THEN earned_premium_5y END     AS earned_premium_5y,
    CASE WHEN n_years_in_window = 5 THEN policy_years_5y   END     AS policy_years_5y,
    CASE WHEN n_years_in_window = 5 THEN n_claims_5y       END     AS n_claims_5y,
    CASE WHEN n_years_in_window = 5
         THEN paid_5y / NULLIF(earned_premium_5y, 0) END           AS loss_ratio_5y,
    CASE WHEN n_years_in_window = 5
         THEN paid_5y - earned_premium_5y END                      AS shortfall_5y,
    earned_premium / NULLIF(contract_years, 0)                     AS avg_premium_per_contract_year,
    (earned_premium - earned_premium_prev)
        / NULLIF(earned_premium_prev, 0)                           AS earned_premium_yoy,
    (contract_years - contract_years_prev)
        / NULLIF(contract_years_prev, 0)                           AS contract_years_yoy,
    (policy_years - policy_years_prev)
        / NULLIF(policy_years_prev, 0)                             AS policy_years_yoy,
    (earned_premium / NULLIF(contract_years, 0))
        / NULLIF(earned_premium_prev / NULLIF(contract_years_prev, 0), 0) - 1
                                                                   AS avg_premium_yoy
FROM windowed AS w;

-- Rank counties within each state, per year, on the latest 5-year window.
-- Only counties with at least {min_earned_premium_5y} of earned premium in the
-- window are ranked. This is a minimum-volume rule, not actuarial credibility:
-- at $1M of premium one maximum residential claim ($250k building + $100k
-- contents) moves the ratio by 35 points; at $100k of premium, by 350.
CREATE OR REPLACE TABLE mart_county_rank AS
WITH counties AS (
    SELECT
        *,
        earned_premium_5y >= {min_earned_premium_5y} AS is_credible
    FROM mart_loss_ratio
    WHERE zone = 'ALL'
      AND county_fips NOT IN ('ALL', 'UNKNOWN')
      AND loss_ratio_5y IS NOT NULL
)
SELECT
    state, county_fips, year,
    earned_premium_5y, paid_5y, loss_ratio_5y, shortfall_5y, is_credible,
    CASE WHEN is_credible THEN RANK() OVER (
        PARTITION BY state, year
        ORDER BY CASE WHEN is_credible THEN loss_ratio_5y END DESC NULLS LAST) END
        AS rank_loss_ratio_5y,
    CASE WHEN is_credible THEN RANK() OVER (
        PARTITION BY state, year
        ORDER BY CASE WHEN is_credible THEN shortfall_5y END DESC NULLS LAST) END
        AS rank_shortfall_5y,
    count(*) FILTER (WHERE is_credible) OVER (PARTITION BY state, year)
        AS n_ranked_counties
FROM counties;
