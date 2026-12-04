"""Unit tests for the window logic in 05_mart_loss_ratio.sql.

Fact tables are built by hand so the rolling ratio, LAG and RANK results can be
checked exactly. County 36001 has NO rows at all for 2013: the year spine must
fill it with zeros, or the 5-year window would silently stretch to 6 years.
"""

import duckdb
import pytest

from pipeline import config
from pipeline.build import render

PARAMS = {"start_year": 2010, "end_year": 2017, "min_earned_premium_5y": 300}


@pytest.fixture()
def con():
    c = duckdb.connect()
    c.execute("""CREATE TABLE fct_premium (state VARCHAR, county_fips VARCHAR, zone VARCHAR,
                 year INTEGER, earned_premium DOUBLE, written_premium DOUBLE,
                 contract_years DOUBLE, policy_years DOUBLE, n_policy_terms_started BIGINT)""")
    c.execute("""CREATE TABLE fct_claims (state VARCHAR, county_fips VARCHAR, zone VARCHAR,
                 year INTEGER, n_claims BIGINT, n_paid_claims BIGINT, paid_building DOUBLE,
                 paid_contents DOUBLE, paid_icc DOUBLE, paid_total DOUBLE)""")
    prem, claims = [], []
    for y in range(2010, 2018):
        if y != 2013:
            prem.append(("NY", "36001", "A", y, 100.0))   # gap year 2013
        prem.append(("NY", "36003", "A", y, 100.0))
        prem.append(("NY", "36005", "A", y, 10.0))        # too small to rank
        prem.append(("NY", "36007", "X", y, 100.0))
    claims += [("NY", "36001", "A", 2012, 1000.0), ("NY", "36001", "A", 2014, 50.0),
               ("NY", "36003", "A", 2017, 525.0), ("NY", "36005", "A", 2017, 1000.0),
               ("NY", "36007", "X", 2015, 525.0)]
    c.executemany("INSERT INTO fct_premium VALUES (?, ?, ?, ?, ?, ?, 1, 1, 1)",
                  [p + (p[4],) for p in prem])
    c.executemany("INSERT INTO fct_claims VALUES (?, ?, ?, ?, 1, 1, ?, 0, 0, ?)",
                  [cl + (cl[4],) for cl in claims])
    c.execute(render((config.SQL_DIR / "05_mart_loss_ratio.sql").read_text(), PARAMS))
    yield c
    c.close()


def lr5(con, county, year, zone="ALL"):
    return con.execute("""SELECT loss_ratio_5y FROM mart_loss_ratio
                          WHERE county_fips = ? AND zone = ? AND year = ?""",
                       [county, zone, year]).fetchone()[0]


def test_spine_fills_missing_year(con):
    row = con.execute("""SELECT earned_premium, paid_total FROM mart_loss_ratio
                         WHERE county_fips = '36001' AND zone = 'A' AND year = 2013""").fetchone()
    assert row == (0, 0)


def test_rolling_ratio_is_ratio_of_sums_over_five_calendar_years(con):
    assert lr5(con, "36001", 2013) is None                       # only 4 years so far
    assert lr5(con, "36001", 2014) == pytest.approx(1050 / 400)  # 2010-2014, 2013 = 0 premium
    assert lr5(con, "36001", 2016) == pytest.approx(1050 / 400)  # 2012-2016
    assert lr5(con, "36001", 2017) == pytest.approx(50 / 400)    # Sandy-style year has rolled off


def test_lag_year_over_year(con):
    yoy = dict(con.execute("""SELECT year, earned_premium_yoy FROM mart_loss_ratio
                              WHERE county_fips = '36001' AND zone = 'A'""").fetchall())
    assert yoy[2010] is None              # no prior year
    assert yoy[2013] == pytest.approx(-1.0)
    assert yoy[2014] is None              # prior year premium was 0


def test_rollups_add_up(con):
    total = con.execute("""SELECT earned_premium FROM mart_loss_ratio
                           WHERE county_fips = 'ALL' AND zone = 'ALL' AND year = 2015""").fetchone()[0]
    assert total == pytest.approx(100 + 100 + 10 + 100)
    by_zone = con.execute("""SELECT zone, paid_total FROM mart_loss_ratio
                             WHERE county_fips = 'ALL' AND year = 2015 ORDER BY zone""").fetchall()
    assert by_zone == [("A", 0), ("ALL", 525), ("X", 525)]


def test_rank_with_ties_and_credibility(con):
    ranks = {r[0]: r[1:] for r in con.execute("""
        SELECT county_fips, rank_loss_ratio_5y, rank_shortfall_5y, is_credible, n_ranked_counties
        FROM mart_county_rank WHERE year = 2017""").fetchall()}
    assert ranks["36003"][:2] == (1, 1)       # 525 / 500 = 1.05
    assert ranks["36007"][:2] == (1, 1)       # tie at 1.05
    assert ranks["36001"][:2] == (3, 3)       # RANK skips to 3 after a tie
    assert ranks["36005"][0] is None          # 50 of premium in window < 300 floor
    assert ranks["36005"][2] is False
    assert ranks["36003"][3] == 3
