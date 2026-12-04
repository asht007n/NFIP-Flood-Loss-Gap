-- 03_fct_premium.sql
-- Earned premium and exposure by state x county x zone x calendar year.
--
-- Why earned, not written: a policy written in July 2012 covers half of 2012
-- and half of 2013. Claims are counted by year of loss, so premium has to be
-- spread over the same calendar years the policy was actually in force.
--
-- Cancellations: a cancelled record still shows its full term
-- (policyTerminationDate = scheduled expiry) and its full premium. In New York,
-- 1.7% of records are cancelled mid-term and another 1.7% are flat cancellations,
-- cancelled on or before their effective date and so never in force. A sample of
-- cancellation reason codes is mostly "building sold" and cancel-and-rewrite
-- cases, where a new record carries the premium (docs/data_notes.md). So coverage
-- ends on the cancellation date and only the premium for the days actually in
-- force is earned; the rest is treated as refunded or moved to the rewrite. Flat
-- cancellations earn nothing.
--
--   earned(y)       = premium * days_in_force(y) / contract_term_days
--   contract_years  = days_in_force / 365.25, one per policy record (a contract)
--   policy_years    = insured units (policyCount) * days_in_force / 365.25;
--                     a condo association contract can insure hundreds of units
--   written_premium = the whole term premium, credited to the year it starts
--
-- Records that can't be used are excluded here and counted in
-- dq_policy_exclusions so the build can report them.

CREATE OR REPLACE TABLE stg_policy_terms AS
SELECT
    p.*,
    date_diff('day', eff_date, term_date)                       AS term_days,
    CASE WHEN cancel_date IS NOT NULL AND cancel_date < term_date
         THEN cancel_date ELSE term_date END                    AS cover_end
FROM stg_policies AS p;

CREATE OR REPLACE TABLE dq_policy_exclusions AS
SELECT
    count(*)                                                                  AS n_records,
    count(*) FILTER (WHERE eff_date IS NULL OR term_date IS NULL)             AS n_missing_dates,
    count(*) FILTER (WHERE term_days <= 0)                                    AS n_nonpositive_term,
    count(*) FILTER (WHERE term_days > {max_term_days})                       AS n_term_too_long,
    count(*) FILTER (WHERE premium IS NULL)                                   AS n_missing_premium,
    count(*) FILTER (WHERE term_days > 0 AND cover_end <= eff_date)           AS n_cancelled_before_start,
    count(*) FILTER (WHERE term_days > 0 AND cover_end > eff_date
                       AND cover_end < term_date)                             AS n_cancelled_mid_term,
    sum(premium) FILTER (WHERE term_days > 0 AND cover_end > eff_date
                       AND cover_end < term_date)                             AS premium_on_cancelled_terms,
    sum(premium * (1 - date_diff('day', eff_date, cover_end) / term_days))
        FILTER (WHERE term_days > 0 AND term_days <= {max_term_days}
                  AND cover_end > eff_date AND cover_end < term_date)         AS premium_unearned_on_cancellation
FROM stg_policy_terms;

CREATE OR REPLACE TABLE fct_premium AS
WITH valid AS (
    SELECT
        state, county_fips, zone, eff_date, cover_end, term_days,
        CAST(premium AS DOUBLE)                AS premium,
        COALESCE(policy_count, 1)              AS policy_count
    FROM stg_policy_terms
    WHERE eff_date IS NOT NULL
      AND term_date IS NOT NULL
      AND term_days > 0
      AND term_days <= {max_term_days}
      AND cover_end > eff_date
      AND premium IS NOT NULL
),
segments AS (
    -- one row per calendar year the coverage touches (cover_end is exclusive)
    SELECT
        v.*,
        unnest(range(year(v.eff_date), year(v.cover_end - 1) + 1)) AS cal_year
    FROM valid AS v
),
earned AS (
    SELECT
        state, county_fips, zone, cal_year, term_days, premium, policy_count,
        year(eff_date) = cal_year AS is_first_segment,
        date_diff('day',
                  greatest(eff_date,  make_date(cal_year, 1, 1)),
                  least(cover_end,    make_date(cal_year + 1, 1, 1))) AS days_in_force
    FROM segments
)
SELECT
    state,
    county_fips,
    zone,
    CAST(cal_year AS INTEGER)                                         AS year,
    sum(premium * days_in_force / term_days)                          AS earned_premium,
    sum(CASE WHEN is_first_segment THEN premium ELSE 0 END)           AS written_premium,
    sum(days_in_force / 365.25)                                       AS contract_years,
    sum(policy_count * days_in_force / 365.25)                        AS policy_years,
    count(*) FILTER (WHERE is_first_segment)                          AS n_policy_terms_started
FROM earned
GROUP BY ALL;
