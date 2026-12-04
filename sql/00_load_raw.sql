-- 00_load_raw.sql
-- Load the three extracts exactly as pulled. Everything is read as text so no
-- value is silently re-typed on the way in (a census GEOID like 010010201001
-- would lose its leading zero if it were guessed to be a number). Types are set
-- explicitly in the staging step. File paths in braces are filled in by build.py.

CREATE OR REPLACE TABLE raw_claims AS
SELECT * FROM read_csv('{claims_file}', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_policies AS
SELECT * FROM read_csv('{policies_file}', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_penetration AS
SELECT * FROM read_csv('{penetration_file}', header = true, all_varchar = true);

-- Flood-zone groups. SFHA (the 1%-annual-chance floodplain, where lenders
-- require flood insurance) = all A and V zones. B, C and X are outside it.
CREATE OR REPLACE TABLE dim_zone (
    zone        VARCHAR PRIMARY KEY,
    zone_label  VARCHAR,
    is_sfha     BOOLEAN
);
INSERT INTO dim_zone VALUES
    ('V', 'V zones: coastal high hazard (SFHA)', true),
    ('A', 'A zones: 1% annual chance (SFHA)',    true),
    ('X', 'X/B/C: outside the SFHA',             false),
    ('D', 'D: undetermined risk',                 false),
    ('U', 'Unknown / not reported',               false);

-- State postal code -> 2-digit state FIPS. Used to check that a record's
-- census GEOID actually falls in the state the record says it is in.
CREATE OR REPLACE TABLE dim_state (state VARCHAR PRIMARY KEY, state_fips VARCHAR);
INSERT INTO dim_state VALUES
    ('AL','01'),('AK','02'),('AZ','04'),('AR','05'),('CA','06'),('CO','08'),
    ('CT','09'),('DE','10'),('DC','11'),('FL','12'),('GA','13'),('HI','15'),
    ('ID','16'),('IL','17'),('IN','18'),('IA','19'),('KS','20'),('KY','21'),
    ('LA','22'),('ME','23'),('MD','24'),('MA','25'),('MI','26'),('MN','27'),
    ('MS','28'),('MO','29'),('MT','30'),('NE','31'),('NV','32'),('NH','33'),
    ('NJ','34'),('NM','35'),('NY','36'),('NC','37'),('ND','38'),('OH','39'),
    ('OK','40'),('OR','41'),('PA','42'),('RI','44'),('SC','45'),('SD','46'),
    ('TN','47'),('TX','48'),('UT','49'),('VT','50'),('VA','51'),('WA','53'),
    ('WV','54'),('WI','55'),('WY','56'),('AS','60'),('GU','66'),('MP','69'),
    ('PR','72'),('VI','78');

-- The decision rule, as a macro so it can be unit-tested on its own.
--   credible     : enough earned premium over the window to judge (see 06)
--   lr           : loss ratio over the window
--   without_nfip : residential structures without an NFIP contract
--   freq / state_freq : claims per 1,000 contract-years, county vs state
CREATE OR REPLACE MACRO priority_tier(credible, lr, without_nfip, freq, state_freq, min_without) AS
    CASE
        WHEN credible IS NOT TRUE                          THEN 'Thin data'
        WHEN lr > 1 AND without_nfip >= min_without         THEN '1. Mitigate and expand coverage'
        WHEN lr > 1                                         THEN '2. Mitigate'
        WHEN without_nfip >= min_without AND freq >= state_freq
                                                            THEN '3. Expand coverage'
        ELSE '4. Monitor'
    END;

CREATE OR REPLACE MACRO zone_group(z) AS
    CASE
        WHEN z IS NULL OR trim(z) = ''                 THEN 'U'
        WHEN upper(trim(z)) LIKE 'V%'                  THEN 'V'
        WHEN upper(trim(z)) LIKE 'A%'                  THEN 'A'
        WHEN upper(trim(z)) IN ('B', 'C')
          OR upper(trim(z)) LIKE 'X%'                  THEN 'X'
        WHEN upper(trim(z)) = 'D'                      THEN 'D'
        ELSE 'U'
    END;
