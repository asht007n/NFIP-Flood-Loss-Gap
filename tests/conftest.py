"""Synthetic raw files with hand-computable answers.

Every number asserted in the tests can be worked out on paper from the rows
below; the comments show the arithmetic.
"""

import csv
import gzip
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import config  # noqa: E402

QUEENS, ALBANY, NJ_GEOID = "36081", "36001", "340030001001"


def claim(**kw):
    row = dict.fromkeys(config.CLAIMS["columns"], "")
    row.update({k: str(v) for k, v in kw.items()})
    return row


def policy(**kw):
    row = dict.fromkeys(config.POLICIES["columns"], "")
    row.update({k: str(v) for k, v in kw.items()})
    return row


CLAIMS = [
    # Queens, A zone, Sandy: 1,000 building + 500 contents = 1,500 paid in 2012
    claim(id=1, state="NY", countyCode=QUEENS, censusGeoid=QUEENS + "0001001",
          dateOfLoss="2012-10-29T00:00:00.000Z", yearOfLoss=2012, ratedFloodZone="AE",
          amountPaidOnBuildingClaim="1000.00", amountPaidOnContentsClaim="500.00",
          amountPaidOnIncreasedCostOfComplianceClaim="0.00", causeOfDamage="1",
          floodEvent="Hurricane Sandy", policyCount=1),
    # Queens, X zone (outside SFHA), Ida: 2,000 paid in 2011 (date moved to keep the fixture small)
    claim(id=2, state="NY", countyCode=QUEENS, censusGeoid=QUEENS + "0002001",
          dateOfLoss="2011-09-01T00:00:00.000Z", yearOfLoss=2011, ratedFloodZone="X",
          amountPaidOnBuildingClaim="2000.00", causeOfDamage="4",
          floodEvent="Hurricane Ida", policyCount=1),
    # Queens, closed without payment: blank amounts count as 0, still a claim
    claim(id=3, state="NY", countyCode=QUEENS, censusGeoid=QUEENS + "0003001",
          dateOfLoss="2011-05-01T00:00:00.000Z", yearOfLoss=2011, ratedFloodZone="A04",
          policyCount=1),
    # No census GEOID: falls back to countyCode; V08 maps to V
    claim(id=4, state="NY", countyCode=QUEENS, censusGeoid="",
          dateOfLoss="2012-10-30T00:00:00.000Z", yearOfLoss=2012, ratedFloodZone="V08",
          amountPaidOnBuildingClaim="250.00", floodEvent="Hurricane Sandy",
          causeOfDamage="1", policyCount=1),
    # GEOID in New Jersey on a New York record: county becomes UNKNOWN
    claim(id=5, state="NY", countyCode="", censusGeoid=NJ_GEOID,
          dateOfLoss="2012-10-30T00:00:00.000Z", yearOfLoss=2012, ratedFloodZone="AE",
          amountPaidOnBuildingClaim="100.00", floodEvent="Hurricane Sandy", policyCount=1),
    # Albany, A zone, 2011: 300 paid
    claim(id=6, state="NY", countyCode=ALBANY, censusGeoid=ALBANY + "0001001",
          dateOfLoss="2011-08-28T00:00:00.000Z", yearOfLoss=2011, ratedFloodZone="A",
          amountPaidOnBuildingClaim="300.00", causeOfDamage="2",
          floodEvent="Hurricane Irene", policyCount=1),
    # Alabama record: GEOID with a leading zero must stay "01001"
    claim(id=7, state="AL", countyCode="01001", censusGeoid="010010201001",
          dateOfLoss="2011-04-01T00:00:00.000Z", yearOfLoss=2011, ratedFloodZone="C",
          amountPaidOnBuildingClaim="40.00", policyCount=1),
    # NJ GEOID but a valid NY countyCode: falls back to countyCode (2013, outside the window)
    claim(id=9, state="NY", countyCode=ALBANY, censusGeoid=NJ_GEOID,
          dateOfLoss="2013-01-15T00:00:00.000Z", yearOfLoss=2013, ratedFloodZone="A",
          amountPaidOnBuildingClaim="5.00", policyCount=1),
    # Latest loss date in the file drives the default end year (2013 -> 2012)
    claim(id=8, state="NY", countyCode=ALBANY, censusGeoid=ALBANY + "0001001",
          dateOfLoss="2013-06-01T00:00:00.000Z", yearOfLoss=2013, ratedFloodZone="A",
          amountPaidOnBuildingClaim="10.00", policyCount=1),
]

POLICIES = [
    # P1 Queens AE: 2010-07-01 -> 2011-07-01 (365 days), premium 730
    #   2010: 184 days -> 368.00 ; 2011: 181 days -> 362.00
    policy(id=101, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2010-07-01T00:00:00.000Z",
           policyTerminationDate="2011-07-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=730, policyCount=1, policyTermIndicator=1),
    # P2 Queens X: calendar 2011 (365 days), premium 365 -> 2011: 365.00
    policy(id=102, propertyState="NY", censusGeoid=QUEENS + "0002001", ratedFloodZone="X",
           policyEffectiveDate="2011-01-01T00:00:00.000Z",
           policyTerminationDate="2012-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=365, policyCount=1, policyTermIndicator=1),
    # P3 Albany A, 3-year term 2010-01-01 -> 2013-01-01 (1,096 days, 2012 is a leap year)
    #   premium 1,096 -> 2010: 365, 2011: 365, 2012: 366 ; policyCount 2 -> 2 policy-years/yr
    policy(id=103, propertyState="NY", censusGeoid=ALBANY + "0001001", ratedFloodZone="A",
           policyEffectiveDate="2010-01-01T00:00:00.000Z",
           policyTerminationDate="2013-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=1096, policyCount=2, policyTermIndicator=3),
    # P4 termination before effective date: excluded
    policy(id=104, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2011-05-01T00:00:00.000Z",
           policyTerminationDate="2011-04-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=999, policyCount=1),
    # P5 ten-year term: longer than any legal term, excluded
    policy(id=105, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2010-01-01T00:00:00.000Z",
           policyTerminationDate="2020-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=5000, policyCount=1),
    # P6 Queens AE starting 2009-03-01 (365 days), premium 365
    #   2009: 306 days (outside the analysis window) ; 2010: 59 days -> 59.00
    policy(id=106, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2009-03-01T00:00:00.000Z",
           policyTerminationDate="2010-03-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=365, policyCount=1, policyTermIndicator=1),
    # P7 Queens AE refund of -100 over 2011-03-01 -> 2012-03-01 (366 days)
    #   2011: 306 days -> -83.606557 ; 2012: 60 days -> -16.393443
    policy(id=107, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2011-03-01T00:00:00.000Z",
           policyTerminationDate="2012-03-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=-100, policyCount=1, policyTermIndicator=1),
    # P8 Queens AE 2012 (366 days), premium 732 -> 2012: 732.00 ; effective date
    #   2013-01-01 on P9 sets the policy side of the default end year
    policy(id=108, propertyState="NY", censusGeoid=QUEENS + "0001001", ratedFloodZone="AE",
           policyEffectiveDate="2012-01-01T00:00:00.000Z",
           policyTerminationDate="2013-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=732, policyCount=1, policyTermIndicator=1),
    policy(id=109, propertyState="NY", censusGeoid=ALBANY + "0001001", ratedFloodZone="A",
           policyEffectiveDate="2013-01-01T00:00:00.000Z",
           policyTerminationDate="2014-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=100, policyCount=1, policyTermIndicator=1),
    # P11 Queens X, cancelled mid-term: full term 2011 (365 days), premium 365,
    #   cancelled 2011-04-01 -> in force 90 days -> earned 90.00, 90/365.25 policy-years
    policy(id=111, propertyState="NY", censusGeoid=QUEENS + "0002001", ratedFloodZone="X",
           policyEffectiveDate="2011-01-01T00:00:00.000Z",
           policyTerminationDate="2012-01-01T00:00:00.000Z",
           cancellationDateOfFloodPolicy="2011-04-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=365, policyCount=1, policyTermIndicator=1),
    # P12 is a flat cancellation (cancelled on its effective date): no coverage
    policy(id=112, propertyState="NY", censusGeoid=QUEENS + "0002001", ratedFloodZone="X",
           policyEffectiveDate="2011-06-01T00:00:00.000Z",
           policyTerminationDate="2012-06-01T00:00:00.000Z",
           cancellationDateOfFloodPolicy="2011-06-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=500, policyCount=1, policyTermIndicator=1),
    # Alabama policy, leading-zero GEOID
    policy(id=110, propertyState="AL", censusGeoid="010010201001", ratedFloodZone="C",
           policyEffectiveDate="2011-01-01T00:00:00.000Z",
           policyTerminationDate="2012-01-01T00:00:00.000Z",
           totalInsurancePremiumOfThePolicy=200, policyCount=1, policyTermIndicator=1),
]

PENETRATION_HEADER = ["state", "county", "resPenetrationRateSfha", "resPenetrationRate",
                      "resContractsInForceSfha", "resContractsInForce",
                      "totalResStructuresSfha", "totalResStructures", "fipsCode",
                      "asOfDate", "id"]
PENETRATION = [
    # Queens: SFHA structures reported as 0 -> SFHA rate must be dropped
    ["New York", "Queens", "", "0.0372", "6314", "11977", "0", "322316", QUEENS,
     "2026-08-03T00:00:00.000Z", "a"],
    ["New York", "Albany", "0.5000", "0.0100", "50", "100", "100", "10000", ALBANY,
     "2026-08-03T00:00:00.000Z", "b"],
    # SFHA rate above 100% -> dropped
    ["Alabama", "Autauga", "1.5000", "0.0089", "150", "185", "100", "20789", "01001",
     "2026-08-03T00:00:00.000Z", "c"],
    ["New York", "Unknown Counties", "", "", "", "1", "", "", "",
     "2026-08-03T00:00:00.000Z", "d"],
]


def write_gz(path: Path, header, rows, dict_rows=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([r[c] for c in header] if dict_rows else r)


@pytest.fixture()
def raw_dir(tmp_path):
    raw = tmp_path / "raw"
    states = ["NY"]
    write_gz(raw / config.raw_file(config.CLAIMS, states).name, config.CLAIMS["columns"], CLAIMS)
    write_gz(raw / config.raw_file(config.POLICIES, states).name, config.POLICIES["columns"], POLICIES)
    write_gz(raw / config.PENETRATION_FILE.name, PENETRATION_HEADER, PENETRATION, dict_rows=False)
    return raw


def _build(tmp_path, raw_dir):
    import duckdb
    from pipeline.build import build

    db = tmp_path / "test.duckdb"
    summary = build(["NY"], db_path=db, out_dir=tmp_path / "out" / "tableau", raw_dir=raw_dir)
    return duckdb.connect(str(db), read_only=True), summary


@pytest.fixture()
def built(tmp_path, raw_dir):
    """Run the full build on the fixture and return (duckdb connection, summary)."""
    con, summary = _build(tmp_path, raw_dir)
    yield con, summary
    con.close()


@pytest.fixture()
def built_low_floor(tmp_path, raw_dir, monkeypatch):
    """Same build with the credibility floor lowered so the tiny fixture counties qualify."""
    import pipeline.build as b
    monkeypatch.setattr(b, "MIN_EARNED_PREMIUM_PER_YEAR", 100)
    con, summary = _build(tmp_path, raw_dir)
    yield con, summary
    con.close()
