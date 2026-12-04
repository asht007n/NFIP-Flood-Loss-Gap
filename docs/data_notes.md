# Data notes

What the OpenFEMA files actually contain, checked against the live API and the v3
data dictionary on 2026-10-20. The New York numbers come from `pipeline/build.py` and
`pipeline/report.py`. The checks that needed other data (national files, fields this
repo doesn't pull) are listed with the exact query, so they can be rerun.

## The datasets

| Dataset (API name) | Version | Rows (national) | Coverage | Last data refresh |
|---|---|---|---|---|
| NFIP Redacted Claims (`NfipClaims`) | v3 | 2,725,989 | losses from 1978 on (the catalog says 1970-08-31) | 2026-09-09 |
| NFIP Redacted Policies (`NfipPolicies`) | v3 | 74,739,461 | policies from 2009-01-01 on | 2026-09-09 |
| NFIP Residential Penetration Rates (`NfipResidentialPenetrationRates`) | v1 | 3,159 | one row per county, contracts in force as of 2026-08-03 | 2026-08-04 |

Counts and refresh dates come from the catalog:
`https://www.fema.gov/api/open/v1/DataSets?$filter=contains(name,'Nfip')`.

- **v2 is gone.** On 2026-10-20, `/api/open/v2/FimaNfipClaims` returned HTTP 404. FEMA's
  deprecation notice in the v2 responses gave "Data is frozen as of 06/01/2026" and a
  removal date of 2026-10-15. The v3
  names dropped the `Fima` prefix, so older tutorials that call `FimaNfipClaims` or
  `FimaNfipPolicies` no longer work.
- **A field was renamed.** v3 claims call the zone `ratedFloodZone`; the dictionary says it
  was "formerly called floodZone". Field definitions come from
  `https://www.fema.gov/api/open/v1/DataSetFields?$filter=openFemaDataSet eq 'NfipClaims' and datasetVersion eq 3`
  (and the same for `NfipPolicies`).
- **Size.** New York alone has 2,705,125 policy records, more than twice Excel's
  1,048,576-row limit.

## No shared key between claims and policies

In the v3 dictionary, the only identifier in each file is `id`, that file's own record
key. There's no policy number, address or other field that links a claim to the policy
that paid it. The only valid join is on dimensions both files carry (state, county,
flood zone, year), so every table here is aggregated to that grain **before** claims
and premium meet.

## Geography

- **Policies have no `countyCode` field in v3.** County comes from the first five
  characters of `censusGeoid`, the 12-character census block-group code (2 state + 3
  county + 6 tract + 1 block group).
- **Claims have both fields.** The dictionary describes `countyCode` with the example
  "011", but in the data it's the full 5-digit state+county FIPS. The same entry warns
  that it "may not reflect the individual county the property is located", which is why
  the GEOID comes first. Nationally the two agree on 2,569,944 of the 2,570,888 claims
  that have both (99.96%).
  - Query, run with DuckDB against the national file
    `https://www.fema.gov/about/reports-and-data/openfema/v3/NfipClaimsV3.parquet`:
    `SELECT countyCode = substr(censusGeoid,1,5), count(*) FROM 'NfipClaimsV3.parquet'
    WHERE length(countyCode)=5 AND length(censusGeoid)>=5 GROUP BY 1`.
- **Claims county rule.** The GEOID county is used if it's in the record's state, then
  `countyCode` if that is, otherwise `UNKNOWN`. That keeps claims and policies on the
  same geography. Across all New York claims, 833 have neither field, and a further 24
  have a GEOID in another state (7 of those are recovered through `countyCode`).
  `outputs/results.md` gives the 2010-2025 split.
- Everything is read as text and typed explicitly. A GEOID like `010010201001`
  (Alabama) would lose its leading zero if a CSV reader guessed it was a number.

## Claims (New York: 175,430 rows)

- **Paid** = `amountPaidOnBuildingClaim + amountPaidOnContentsClaim +
  amountPaidOnIncreasedCostOfComplianceClaim`. Blank amounts are claims closed without
  payment and count as 0.
- **Gross vs net.** Nationally, gross paid is $89.86B and paid net of recoveries
  (`net*PaymentAmount`) is $89.71B, a 0.2% difference, so gross paid is used.
  - Query on the national file: `SELECT sum(coalesce(amountPaidOnBuildingClaim,0) +
    coalesce(amountPaidOnContentsClaim,0) +
    coalesce(amountPaidOnIncreasedCostOfComplianceClaim,0)),
    sum(coalesce(netBuildingPaymentAmount,0) + coalesce(netContentsPaymentAmount,0) +
    coalesce(netIccPaymentAmount,0)) FROM 'NfipClaimsV3.parquet'`.
- **Blank zones.** `ratedFloodZone` is blank on 22,724 NY claims, almost all before
  2008. From 2010 on it's blank on 159.
- **Paid only.** The public file has no case reserves, so the latest year is still
  developing.
- **`causeOfDamage`.** Every New York value is a single code. NY claims, all years
  (and 2010-2025):

  | Code | Dictionary meaning | NY claims | 2010-2025 |
  |---|---|---|---|
  | 1 | Tidal water overflow | 73,941 | 48,762 |
  | 4 | Accumulation of rainfall or snowmelt | 65,847 | 25,527 |
  | 2 | Stream, river, or lake overflow | 20,679 | 11,190 |
  | 0 | Other causes | 12,024 | 10,091 |
  | 3 | Alluvial fan overflow | 1,633 | 86 |
  | blank | | 1,147 | 776 |
  | 7, 8, 9, A, C, D | erosion, earth movement, closed basin lake, expedited handling | 158 | 47 |
  | 5 | not in the dictionary | 1 | 0 |

  "Other causes" is about one claim in ten from 2010 on. So the Sandy and Ida cause
  shares in the report (tidal, rainfall) are shares of all claims, and they don't add
  to 100%.

## Policies (New York: 2,705,125 rows)

- **One record per policy term.** Records per effective year (2009-2025) run from about
  130,000 to 180,000, in line with policies in force, and terms are almost all 365 or 366 days.
- **`policyCount` counts insured units, not contracts.** A condo association policy
  (RCBAP) is one record that insures many units. The pipeline keeps both measures:
  - `contract_years` gives one per record in force.
  - `policy_years` is weighted by `policyCount`.

  Frequency and take-up trends use contract-years.
- **Cancellations.** A cancelled record keeps its scheduled `policyTerminationDate` and its
  full premium, and the cancellation shows up only in `cancellationDateOfFloodPolicy`.
  - **Mid-term cancellations:** 45,521 records (1.7%).
  - **Flat cancellations:** another 44,894 (1.7%) were cancelled on or before their
    effective date, so they were never in force.
- **The termination date is the scheduled expiry, whatever the dictionary says.** The
  dictionary describes `policyTerminationDate` as the date "the cancellation of a flood
  insurance policy becomes effective - either because it was cancelled or lapsed". The
  data doesn't behave that way:
  - 90,415 NY records have a cancellation date before their termination date.
  - 99.99% of them still show a one-year (365-366 day) term.
  - Only 228 records have the two dates equal.

  So the pipeline ends coverage at the cancellation date, not the termination date.
  Query: `SELECT cancel_date < term_date, median(term_days) FROM stg_policy_terms
  WHERE cancel_date IS NOT NULL GROUP BY 1`.
- **Why coverage ends at the cancellation date.** A sample of 8,000 NY cancelled records
  (4 pages of 2,000, starting at ids 0, 165,000,000, 180,000,000 and 195,000,000) gave
  these reason codes:

  | Code | Meaning | Share of sample |
  |---|---|---|
  | 01 | Building sold or removed | 40.8% |
  | 22 | Cancel/rewrite due to misrating | 17.0% |
  | 04 | Duplicate policies (NFIP) | 6.7% |
  | 24 / 09 | Cancel/rewrite to PRP after map revision / PMR or LOMR with lender release | 5.0% each |
  | 20 | LOMA with lender release | 4.7% |
  | 60 | Voidance prior to effective date | 4.0% |
  | 52 / 25 | Mortgage paid off / Cancel/rewrite to process HFIAA refund | 4.0% each |
  | other | 14 other codes | 9.0% |

  Query:
  `https://www.fema.gov/api/open/v3/NfipPolicies?$filter=propertyState eq 'NY' and cancellationDateOfFloodPolicy ne null and id gt <start>&$orderby=id&$top=2000&$select=id,cancellationVoidanceReasonCode`.
  Rewrites and duplicates have a replacement record that carries the premium, and
  cancelled policies are generally refunded the unused premium. So earning the full
  premium would double count. `outputs/results.md` shows the effect on earned premium.
- **`fullRiskPremium`.** The dictionary defines it as "the chargeable premium for a
  property based on its determined flood risk and the full cost to pay anticipated
  losses and expenses for that property".
  - **Coverage:** it's on 78% of NY records effective in 2020, 86% in 2021, 97% in
    2022 and essentially all from 2023.
  - **Basis:** it's on the same premium-only basis as
    `totalInsurancePremiumOfThePolicy`. The two are equal on 35% of 2025 NY policies,
    while `policyCost` (premium plus reserve fund assessment, federal policy fee and
    HFIAA surcharge) equals it on 0.02%.
- **Occupancy codes changed with Risk Rating 2.0.** The dictionary notes that "2-digit
  codes are for Risk Rating 2.0 policies". The codes that matter here:
  - **Code 3:** "residential building with more than 4 units".
  - **Code 15:** "residential condo association seeking coverage on a building with one
    or more units".

  NY multi-unit records (`policyCount` > 1) were all code 3 through 2020. Code 15 first
  appears in 2021 and is the only code from 2023. So part of the rise in multi-unit
  contracts after 2021 may be recoding (table in `outputs/results.md`).

## Penetration rates

- `resPenetrationRate` = residential contracts in force / residential structures in the
  county. The dictionary says structures are "Derived from National Structure Inventory
  2022". No county is above 100%, and the 14 "Unknown Counties" rows with no FIPS are
  dropped.
- **The SFHA-only rate is unreliable.**
  - Nationally, 593 counties report SFHA contracts in force but zero SFHA residential
    structures, so their rate is blank.
  - In New York that's 33 of 62 counties, including all five NYC boroughs. Queens, for
    example, has 6,314 SFHA contracts and 0 SFHA structures.
  - 27 counties nationally (2 in NY) have an SFHA rate above 100%, e.g. Collier
    County, FL at 25,368% and Jefferson County, NY at 5,567%.
  - The pipeline keeps the SFHA rate only where it has a positive denominator and is at
    most 100% (27 NY counties), and bases decisions on the county-wide rate.
- **Contracts in force count contracts, not units.** "Residential structures without
  NFIP" (structures minus contracts) is approximate, and private flood policies aren't
  counted at all.
