-- 08_export_views.sql
-- Flat views for Tableau: names and labels joined on, nothing recomputed.

CREATE OR REPLACE VIEW v_export_loss_ratio AS
SELECT
    m.state,
    m.county_fips,
    CASE WHEN m.county_fips = 'ALL' THEN 'All counties'
         WHEN m.county_fips = 'UNKNOWN' THEN 'Unknown county'
         ELSE p.county_name END                        AS county_name,
    m.zone,
    CASE WHEN m.zone = 'ALL' THEN 'All zones' ELSE z.zone_label END AS zone_label,
    z.is_sfha,
    m.* EXCLUDE (state, county_fips, zone)
FROM mart_loss_ratio AS m
LEFT JOIN stg_penetration AS p USING (county_fips)
LEFT JOIN dim_zone AS z USING (zone);

CREATE OR REPLACE VIEW v_export_rank AS
SELECT r.state, r.county_fips, p.county_name, r.* EXCLUDE (state, county_fips)
FROM mart_county_rank AS r
LEFT JOIN stg_penetration AS p USING (county_fips);

CREATE OR REPLACE VIEW v_export_events AS
SELECT
    e.state, e.flood_event, e.county_fips,
    CASE WHEN e.county_fips = 'UNKNOWN' THEN 'Unknown county' ELSE p.county_name END AS county_name,
    e.zone, z.zone_label, z.is_sfha,
    e.* EXCLUDE (state, flood_event, county_fips, zone)
FROM mart_events AS e
LEFT JOIN stg_penetration AS p USING (county_fips)
LEFT JOIN dim_zone AS z USING (zone);
