-- 07_mart_events.sql
-- The flood events with the most paid losses in each state, by FEMA's
-- floodEvent label (a few labels are generic, e.g. 'Flooding'), split by county
-- and zone, with the cause of damage. This is the event lens: tidal surge
-- (Sandy) and rainfall (Ida) hit different places and different flood zones.
-- causeOfDamage: 1 = tidal water overflow, 2 = stream, river or lake overflow,
-- 4 = accumulation of rainfall or snowmelt. The dictionary allows several codes
-- in one value (hence LIKE); in the New York data every value is a single code.

CREATE OR REPLACE TABLE mart_events AS
WITH named AS (
    SELECT * FROM stg_claims WHERE flood_event IS NOT NULL
),
event_totals AS (
    SELECT state, flood_event, sum(paid_total) AS event_paid
    FROM named
    GROUP BY state, flood_event
),
top_events AS (
    SELECT state, flood_event
    FROM event_totals
    QUALIFY row_number() OVER (PARTITION BY state ORDER BY event_paid DESC, flood_event) <= {n_top_events}
)
SELECT
    n.state,
    n.flood_event,
    n.county_fips,
    n.zone,
    min(n.date_of_loss)                                         AS first_date_of_loss,
    max(n.date_of_loss)                                         AS last_date_of_loss,
    count(*)                                                    AS n_claims,
    count(*) FILTER (WHERE n.paid_total > 0)                    AS n_paid_claims,
    CAST(sum(n.paid_total) AS DOUBLE)                           AS paid_total,
    count(*) FILTER (WHERE n.cause_of_damage LIKE '%1%')        AS n_tidal,
    count(*) FILTER (WHERE n.cause_of_damage LIKE '%2%')        AS n_riverine,
    count(*) FILTER (WHERE n.cause_of_damage LIKE '%4%')        AS n_rainfall
FROM named AS n
JOIN top_events AS e USING (state, flood_event)
GROUP BY ALL;
