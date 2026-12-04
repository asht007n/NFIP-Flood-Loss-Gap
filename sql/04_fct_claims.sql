-- 04_fct_claims.sql
-- Claims and paid losses by state x county x zone x year of loss.
-- Paid only: the public file has no case reserves, so the most recent year's
-- losses are still developing (see README limitations).

CREATE OR REPLACE TABLE fct_claims AS
SELECT
    state,
    county_fips,
    zone,
    loss_year                                     AS year,
    count(*)                                      AS n_claims,
    count(*) FILTER (WHERE paid_total > 0)        AS n_paid_claims,
    CAST(sum(paid_building) AS DOUBLE)            AS paid_building,
    CAST(sum(paid_contents) AS DOUBLE)            AS paid_contents,
    CAST(sum(paid_icc)      AS DOUBLE)            AS paid_icc,
    CAST(sum(paid_total)    AS DOUBLE)            AS paid_total
FROM stg_claims
GROUP BY ALL;
