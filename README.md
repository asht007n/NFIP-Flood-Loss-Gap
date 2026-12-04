# Where is federal flood insurance losing money in New York, and where are homes uninsured?

An end-to-end pipeline on FEMA's National Flood Insurance Program (NFIP) data:
OpenFEMA v3 API → DuckDB SQL → county rankings, a decision rule and Tableau extracts,
set up to refresh monthly with a GitHub Action.

**The decision:** which New York counties to prioritize for mitigation (cutting the
losses themselves: elevating, floodproofing, buyouts) and for coverage outreach
(getting more homes insured). Lens: New York City, hit by storm surge in Hurricane
Sandy (2012) and by extreme rainfall in Hurricane Ida (2021).

## Results (2010-2025)

Snapshot of the 2026-10-20 build (FEMA data last refreshed 2026-09-09). Every number
below is in [`docs/snapshot_2026-10-20/results.md`](docs/snapshot_2026-10-20/results.md).
`python -m pipeline.report` writes the same report from the database to
`outputs/results.md`, which the monthly refresh overwrites, so this text and the
snapshot stay fixed while `outputs/` moves.

**1. Losses are dominated by one catastrophe year.** Claims paid were $5.15B against
$2.91B of earned premium, a 177% loss ratio. 2012 (Sandy) alone is 82.1% of all
losses; without 2012 the loss ratio is 33.5%, and only 2011 and 2012 were above 100%.
Drop each county's single worst year and no county stays above 100% (the highest is
Oneida at 97%). Sixteen years containing one major surge can't settle whether
premiums cover catastrophe risk. FEMA's own full-risk premium (point 5) says current
prices are below what it estimates the risk costs.

![NY loss ratio by year](docs/snapshot_2026-10-20/figures/statewide_loss_ratio.png)

**2. Outside the mapped floodplain, premiums are lower relative to losses.** Outside
the Special Flood Hazard Area (zones X/B/C, where lenders don't require flood
insurance), insured buildings claimed less often and cost less than inside it: 27.4
claims per 1,000 contract-years against 50.4, and $1,236 of losses per contract-year
against $2,881. But they paid $603 of premium against $1,705, so their loss ratio was
higher: 205% against 169% inside the SFHA, and 45% against 30% without 2012. That
makes it a pricing finding, not a sign that the X zone is more dangerous. Outside-SFHA
claims were $1.34B, 26.0% of all New York losses. The county picture varies:
- **Queens:** the gap holds without Sandy (28% outside against 17% inside).
- **Nassau:** 412% against 243% is almost all 2012; without it, 26% against 24%.
- **Brooklyn, Staten Island, Suffolk and Westchester:** the gap runs the other way.

**3. Ida's NYC claims were mostly outside the SFHA; Sandy's weren't.** Across the five
boroughs, 29% of Sandy claims with a reported zone were outside the SFHA (74% were
tidal flooding), against 57% for Ida (78% rainfall). County-wide take-up in the
boroughs runs from 1.5% of residential structures (Manhattan) to 4.4% (Staten Island);
statewide it's 2.5%.

![Sandy vs Ida](docs/snapshot_2026-10-20/figures/sandy_vs_ida_nyc.png)

**4. The last five years look different.** The rolling 2021-2025 loss ratio is 31.6%.
Westchester (263%) is the only one of 49 ranked counties above 100%, and 83% of its
2021-2025 losses were Ida claims: Ida paid $105.1M in Westchester, against $30.8M
across all five boroughs.

![County ranking](docs/snapshot_2026-10-20/figures/county_rank_5y.png)

**5. Prices are below FEMA's full-risk premium, and fewer contracts are in force.**
- **Pricing:** policies starting in 2025 were charged $192.4M against FEMA's
  full-risk premium of $282.2M for the same policies (68%).
- **Contracts:** contracts in force fell 24.1% from the 2014 peak and 10.0% from
  2020 to 2025. Insured units (`policyCount`) fell only 2.3%, because multi-unit
  contracts rose from 813 to 1,237 contract-years (25,698 to 36,829 unit-years) while
  single-unit contracts fell 10.3%. Part of that rise may be recoding: multi-unit
  records moved from occupancy code 3 to the Risk Rating 2.0 condo code 15 between
  2021 and 2023.
- **NYC:** contracts rose 6% in the Bronx, held flat in Manhattan and fell 5-7% in
  Brooklyn, Queens and Staten Island. Westchester (+21%) and the Bronx are the only
  credible counties where contracts grew.
- **Premium per record:** the mean premium of records starting in 2022 fell to
  $1,234 from $1,433, while the median rose to $618 from $555. That's consistent
  with Risk Rating 2.0 cutting large premiums at renewal while legal caps phase in
  increases (up to 18% a year for primary residences). The table alone doesn't prove
  the cause.

### Recommendation

| Priority | Rule | Counties | Paid minus earned | Residential structures without NFIP |
|---|---|---|---|---|
| 1. Mitigate and expand coverage | lost money, and ≥ 100k structures without NFIP | Nassau, Queens, Suffolk, Staten Island, Brooklyn, Westchester | $2.47B | 1,688,879 |
| 2. Mitigate | lost money | Broome, Tioga, Schoharie, Rockland, Greene, Oneida, Essex | $128.7M | 315,387 |

"Lost money" means the 2010-2025 loss ratio is above 100%: claims alone exceeded
premium, before any expenses. Tier 3 (a large gap with claim frequency at or above
the state's 39.9 per 1,000, without losing money) is part of the rule, but no New York
county lands in it. Five large-gap counties (Erie, Monroe, Onondaga, Manhattan,
Orange) didn't lose money and claimed less often than the state, so they're on
Monitor with the other 31. Thirteen thin-data counties aren't classified.

![Decision map](docs/snapshot_2026-10-20/figures/decision_map.png)

- **Mitigation, coastal.** The five Sandy counties (Nassau, Queens, Suffolk, Staten
  Island, Brooklyn) paid $2.42B more than they earned, more than the state's $2.24B
  net. The other 57 counties together took in $171.5M more than they paid. In each of
  the five, 89-95% of 2010-2025 losses came in 2012, so the case is surge mitigation.
- **Mitigation, inland.**
  - **Single-storm counties.** Broome and Tioga (Tropical Storm Lee) and Schoharie,
    Greene and Essex (Irene) took 84-99% of their losses in 2011.
  - **Multi-event counties.** Rockland and Oneida lost money across several floods:
    Rockland paid $14.1M in Irene, $10.2M in Sandy and $4.8M in Ida. Their loss ratios
    stay at 73% and 97% even without their worst year, so they're the clearest cases
    for mitigating repeated flooding rather than one storm. Oneida's largest losses
    carry no event name in FEMA's file.
- **Coverage outreach.** Outreach closes the protection gap: uninsured households
  rebuild from savings, loans or disaster aid. It doesn't fix the NFIP's results. New
  policies in counties that lost money add expected losses unless they're priced at
  full risk, and 2025 policies were charged 68% of it, so pair outreach with
  risk-based pricing and mitigation.
  - **Where to start.** Within Tier 1, start where take-up is lowest: Brooklyn
    (2.9%), Westchester (3.0%) and Queens (3.7%), which together hold 777,303
    residential structures without an NFIP contract.
  - **Who to reach.** Homes outside the SFHA are the natural audience, because no
    lender requires the cover there and the premiums are lower.
  - **The Bronx and Manhattan** don't meet the rule (loss ratios 35% and 81%), so they
    stay on Monitor.

**How sensitive the tiers are.** The five Sandy counties and Westchester are Tier 1 at
every gap threshold from 100,000 to 200,000 structures, except Staten Island (114,629)
above 150,000. At 75,000, Rockland and Oneida join; at 50,000, Broome does too.
Between credibility floors of $150,000 and $250,000 a year, the lost-money list changes
by one county at each end (Clinton joins at $150,000, Essex drops at $250,000). Tables
are in the snapshot.

## Data

| OpenFEMA dataset | Version | Pulled for New York | National size |
|---|---|---|---|
| NFIP Redacted Claims (`NfipClaims`) | v3 | 175,430 claims, losses 1978-2026 | 2,725,989 |
| NFIP Redacted Policies (`NfipPolicies`) | v3 | 2,705,125 policy records, effective 2009-2026 | 74,739,461 |
| NFIP Residential Penetration Rates | v1 | all 3,159 county rows (contracts in force 2026-08-03) | 3,159 |

The pipeline uses v3. The v2 datasets were frozen on 2026-06-01 and the v2 endpoints removed on
2026-10-15 (`/api/open/v2/FimaNfipClaims` now returns 404), and the v3 names dropped
the `Fima` prefix. New York's policies alone are more than twice Excel's
1,048,576-row limit. [`docs/data_notes.md`](docs/data_notes.md) covers what the files
actually contain, the problems found and the queries used to find them.

## Method, and why

1. **Pull filtered extracts from the API.** The national policies file is a 3.7 GB
   parquet. `pipeline/download.py` asks the v3 API for New York rows only, 10,000 per
   call, as CSV. It pages with a keyset (`id gt <last id>`, ordered by `id`) rather
   than `$skip`, so rows can't be skipped or repeated if the data shifts mid-pull,
   and it fails if the row count doesn't match the API's own count.
2. **Type everything explicitly.** All columns load as text and are cast in staging
   SQL, so a census code like `010010201001` can't lose its leading zero and a bad date
   fails loudly instead of becoming NULL.
3. **Join at the aggregate level.** The redacted claims and policies files share no
   policy key: each has only its own record `id`. So both are aggregated to state ×
   county × flood zone × year and joined on those keys.
   - **Policies:** the v3 file has no `countyCode` field, so county comes from the
     census GEOID.
   - **Claims:** they use the GEOID too, because FEMA's dictionary warns that the
     claims `countyCode` "may not reflect the individual county the property is
     located". They fall back to `countyCode` only when the GEOID is missing or out of
     state: 292 claims and $18.0M paid in 2010-2025. That's at most 7.7% of any one
     county's losses (Hamilton), and it changes no county's lost-money status.
   - **No usable county:** 86 claims (0.07% of paid).
4. **Earn premium by day, and stop at cancellation.** A policy written in July 2012
   covers half of 2012 and half of 2013, so each term's premium is earned pro rata by
   days in each calendar year. Cancelled records keep their full scheduled term and
   full premium, and the cancellation shows only in a separate date field:
   - **Flat cancellations (1.7% of records):** cancelled on or before the effective
     date, so never in force. They earn nothing.
   - **Mid-term cancellations (another 1.7%):** coverage ends at the cancellation
     date. A sample of cancellation reasons was mostly "building sold" and
     cancel-and-rewrite cases, where a new record carries the premium.

   Ignoring cancellations would add $102.0M (3.5%) to 2010-2025 earned premium, $72.3M
   of it from flat cancellations and $29.7M from mid-term ones. The build checks that
   earned premium reconciles to the policy terms.
5. **Start in 2010, not 2009.** The policies file begins with terms effective
   2009-01-01, so a policy written in 2008 and still in force in 2009 is missing.
   Calendar 2009 is therefore short of earned premium, which would inflate its loss
   ratio. The window ends with the last complete calendar year in the data.
6. **Use multi-year loss ratios.** Counties are compared on a rolling 5-year loss ratio
   computed as a ratio of sums (5 years of paid / 5 years of earned), not an average
   of yearly ratios. A year spine fills empty years with zeros before the window
   functions run, so a 5-row window always means 5 calendar years.
7. **A minimum-volume rule for credibility.** A county counts only with at least
   $200,000 a year of earned premium on average over the window being judged: $1M for
   a 5-year ranking, $3.2M for 2010-2025. One maximum residential claim ($250,000
   building plus $100,000 contents) moves the loss ratio on $1M of premium by 35 points,
   and on $100,000 by 350. 13 of 62 counties fall short. This is a volume floor, not actuarial
   credibility weighting. Blending thin counties toward the state ratio is the natural
   next step.
8. **`RANK()` and `LAG()`.** Counties are ranked within the state on the 5-year loss
   ratio and on dollars lost. `LAG()` gives year-over-year change in contracts in force
   and in average premium per contract.
9. **The decision rule.** A county lost money if its loss ratio over 2010-2025 is above
   100%. It has a large gap if at least 100,000 residential structures, county-wide,
   have no NFIP contract (11 of 62 counties qualify): the scale at which a county
   campaign makes sense, and a threshold the sensitivity table tests.
   - **Tiers:** (1) lost money with a large gap, (2) lost money, (3) a large gap and
     claims at least as frequent as the state's, (4) monitor.
   - **Where it lives:** the rule is a SQL macro in `sql/00_load_raw.sql`, applied in
     `sql/06_mart_county_gap.sql`. The thresholds are in `pipeline/build.py`.

The SQL lives in [`sql/`](sql/) and `pipeline/build.py` runs it in order:
`00_load_raw` → `01_stg_claims` → `02_stg_policies` → `03_fct_premium` →
`04_fct_claims` → `05_mart_loss_ratio` (GROUPING SETS roll-ups, year spine, rolling
window, LAG, RANK) → `06_mart_county_gap` → `07_mart_events` → `08_export_views`.

## Limitations

- **Paid, not incurred.** The public claims file has no case reserves, so recent years
  are still developing and their loss ratios are a floor.
- **A loss ratio is not the NFIP's full financial result.** It leaves out operating and
  agent expenses, interest on the program's Treasury debt, reinsurance, and the fees
  and surcharges on top of premium.
- **This is a portfolio view, not a policy-level one.** Without a shared key, a claim
  can't be tied to the premium of the policy that paid it.
- **Zones are the rated zones, and maps change.** Inside or outside the SFHA means the
  zone used to rate the policy.
  - **Maps have moved:** of the 2010-2025 claims rated outside the SFHA that have a
    current-map zone, 25% are now mapped inside it.
  - **Rating no longer uses the zone:** since Risk Rating 2.0 (new policies from
    October 1, 2021, renewals from April 1, 2022), the zone doesn't set the premium,
    though it still decides mandatory purchase.
- **Take-up is approximate, county-wide and a snapshot.** It's FEMA's residential
  contracts divided by residential structures, as of 2026-08-03.
  - **What it misses:** one contract can cover a multi-unit building, and private
    flood policies aren't counted.
  - **Structures without NFIP:** total residential structures minus contracts,
    across the whole county, not only flood-exposed buildings.
  - **SFHA-only rates:** unusable for 33 of 62 NY counties (including all five
    boroughs) and over 100% for 2 more, so take-up inside or outside the SFHA can't be
    measured here.
- **Bases differ.** Claim frequency and loss ratios cover all NFIP contracts,
  residential and not, while take-up is residential only. Claim counts include claims
  closed without payment. Insured buildings aren't a random sample either: lenders
  require insurance in the riskiest places.
- **Coding changes.** Risk Rating 2.0 introduced new occupancy codes, which affects
  multi-unit counts from 2021 on. Many claims carry no event name.
- **Cancellations rest on an assumption.** Earning nothing on flat cancellations is
  unambiguous. Ending mid-term cancellations at the cancellation date is the
  assumption, and it moves earned premium by $29.7M.
- **One state.** The pipeline accepts any list of states. A national pull is 74.7M
  policy rows, at which point FEMA's full parquet file is the better route.

## How to run

```bash
git clone https://github.com/asht007n/NFIP-Flood-Loss-Gap.git
cd NFIP-Flood-Loss-Gap
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m pytest -q                 # 39 tests on synthetic data, no network
python -m pipeline.download NY      # about 300 API calls
python -m pipeline.build NY         # DuckDB tables, data checks, outputs/tableau/*.csv
python -m pipeline.report           # outputs/results.md
python -m pipeline.figures          # outputs/figures/*.png
```

The raw extracts (about 60 MB gzipped) and `data/nfip.duckdb` are gitignored. To
explore them, run `duckdb data/nfip.duckdb`, then
`SELECT * FROM mart_county_gap ORDER BY shortfall_full DESC;`.

## Testing and reproducibility

- 39 tests check the SQL against hand-computed answers on a synthetic fixture,
  covering the window functions, the decision rule, the build and the downloader
  (against a mocked API).
- Two builds from the same extracts give byte-identical outputs.
  `outputs/manifest.json` records the row counts, id ranges and SHA-256 hashes of
  the extracts behind the 2026-10-20 snapshot.
- A GitHub Action ([`.github/workflows/refresh.yml`](.github/workflows/refresh.yml))
  reruns the tests, pull and build on the 3rd of each month and commits `outputs/`
  only if something changed.

## Repo layout

```
pipeline/   config.py, download.py, build.py, report.py, figures.py
sql/        00-08, run in order
tests/      synthetic fixture with hand-computed answers; window, rule, build and downloader tests
outputs/    tableau/*.csv, figures/*.png, results.md, build_summary.json, manifest.json (refreshed)
docs/       data_notes.md, snapshot_2026-10-20/ (the results quoted above)
```

Data: FEMA OpenFEMA. This product uses the OpenFEMA API but is not endorsed by FEMA.
Code: MIT.
