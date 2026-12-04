"""End-to-end build on the synthetic fixture (see conftest.py for the arithmetic)."""

import pytest

from tests.conftest import ALBANY, QUEENS


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def test_default_end_year_is_last_complete_year(built):
    _, summary = built
    # claims run to 2013-06-01, policies start up to 2013-01-01 -> last full year 2012
    assert summary["params"]["end_year"] == 2012
    assert summary["params"]["start_year"] == 2010


def test_county_and_zone_mapping(built):
    con, _ = built
    rows = dict(con.execute("SELECT claim_id, county_fips || '|' || zone FROM stg_claims").fetchall())
    assert rows[1] == f"{QUEENS}|A"          # AE -> A
    assert rows[2] == f"{QUEENS}|X"          # X stays outside SFHA
    assert rows[3] == f"{QUEENS}|A"          # A04 -> A
    assert rows[4] == f"{QUEENS}|V"          # no GEOID: countyCode fallback; V08 -> V
    assert rows[5] == "UNKNOWN|A"            # NJ GEOID on a NY record
    assert rows[7] == "01001|X"              # leading zero kept; C -> X group
    assert rows[9] == f"{ALBANY}|A"          # out-of-state GEOID, valid countyCode
    src = dict(con.execute("SELECT claim_id, county_source FROM stg_claims").fetchall())
    assert (src[1], src[4], src[5], src[9]) == ("censusGeoid", "countyCode", "none", "countyCode")


def test_blank_amounts_are_zero_paid_claims(built):
    con, _ = built
    assert one(con, "SELECT paid_total FROM stg_claims WHERE claim_id = 3") == 0
    assert one(con, f"""SELECT n_claims FROM fct_claims
                        WHERE county_fips = '{QUEENS}' AND zone = 'A' AND year = 2011""") == 1


def test_earned_premium_pro_rata(built):
    con, _ = built
    ep = {(r[0], r[1], r[2]): r[3] for r in con.execute(
        "SELECT county_fips, zone, year, earned_premium FROM fct_premium").fetchall()}
    assert ep[(QUEENS, "A", 2010)] == pytest.approx(368 + 59)                  # P1 + P6
    assert ep[(QUEENS, "A", 2011)] == pytest.approx(362 - 100 * 306 / 366)     # P1 + refund P7
    assert ep[(QUEENS, "A", 2012)] == pytest.approx(732 - 100 * 60 / 366)      # P8 + P7
    assert ep[(QUEENS, "X", 2011)] == pytest.approx(365 + 90)                  # P2 + cancelled P11
    assert ep[(ALBANY, "A", 2012)] == pytest.approx(366)                       # leap year share
    assert ep[(QUEENS, "A", 2009)] == pytest.approx(306)                       # kept in fact table


def test_policy_years_count_units_contract_years_count_records(built):
    con, _ = built
    py, cy = con.execute(f"""SELECT policy_years, contract_years FROM fct_premium
                             WHERE county_fips = '{ALBANY}' AND year = 2010""").fetchone()
    assert py == pytest.approx(2 * 365 / 365.25)   # policyCount = 2 insured units
    assert cy == pytest.approx(365 / 365.25)       # but one contract


def test_bad_terms_excluded_and_counted(built):
    con, summary = built
    dq = summary["dq_policy_exclusions"]
    assert dq["n_nonpositive_term"] == 1
    assert dq["n_term_too_long"] == 1
    assert dq["n_cancelled_before_start"] == 1                     # P12
    assert dq["n_cancelled_mid_term"] == 1                         # P11
    assert dq["premium_unearned_on_cancellation"] == pytest.approx(365 - 90)
    # written premium keeps the full term premium of P11; P12 never started
    assert one(con, "SELECT sum(written_premium) FROM fct_premium") == pytest.approx(
        730 + 365 + 1096 + 365 - 100 + 732 + 100 + 200 + 365)


def test_cancelled_term_stops_earning_at_cancellation(built):
    con, _ = built
    py = one(con, f"""SELECT policy_years FROM fct_premium
                      WHERE county_fips = '{QUEENS}' AND zone = 'X' AND year = 2011""")
    assert py == pytest.approx(365 / 365.25 + 90 / 365.25)


def test_state_totals_and_loss_ratio(built):
    con, summary = built
    ny = next(s for s in summary["state_totals"] if s["state"] == "NY")
    assert ny["earned_premium"] == pytest.approx(1786 + 90 + 1096)
    assert ny["paid_total"] == pytest.approx(1500 + 2000 + 0 + 250 + 100 + 300)
    lr = one(con, f"""SELECT loss_ratio FROM mart_loss_ratio
                      WHERE county_fips = '{QUEENS}' AND zone = 'ALL' AND year = 2012""")
    assert lr == pytest.approx((1500 + 250) / (732 - 100 * 60 / 366))


def test_loss_window_excludes_out_of_range_years(built):
    con, _ = built
    years = [r[0] for r in con.execute("SELECT DISTINCT year FROM mart_loss_ratio ORDER BY 1").fetchall()]
    assert years == [2010, 2011, 2012]


def test_penetration_sfha_rate_dropped_when_unusable(built):
    con, _ = built
    rates = dict(con.execute(
        "SELECT county_fips, res_penetration_rate_sfha FROM stg_penetration").fetchall())
    assert rates[QUEENS] is None        # 0 SFHA structures in FEMA's file
    assert rates["01001"] is None       # SFHA "rate" of 150%
    assert rates[ALBANY] == pytest.approx(0.5)
    assert one(con, "SELECT count(*) FROM stg_penetration WHERE county_fips IS NULL") == 0


def test_county_gap_row(built):
    con, _ = built
    row = con.execute(f"""SELECT paid_full, earned_premium_full, n_claims_full,
                                 share_paid_outside_sfha, res_structures_without_nfip, county_name
                          FROM mart_county_gap WHERE county_fips = '{QUEENS}'""").fetchone()
    assert row[0] == pytest.approx(3750)
    assert row[1] == pytest.approx(1786 + 90)
    assert row[2] == 4
    assert row[3] == pytest.approx(2000 / 3750)
    assert row[4] == 322316 - 11977
    assert row[5] == "Queens"


def test_county_gap_zone_split_and_worst_year(built):
    con, _ = built
    r = con.execute(f"""SELECT worst_year, share_paid_in_worst_year, loss_ratio_ex_worst_year,
                               loss_ratio_outside_sfha, loss_ratio_sfha, priority
                        FROM mart_county_gap WHERE county_fips = '{QUEENS}'""").fetchone()
    ep_2011 = 362 - 100 * 306 / 366 + 365 + 90                # A + X earned in 2011
    ep_a_total = 427 + (362 - 100 * 306 / 366) + (732 - 100 * 60 / 366)
    assert r[0] == 2011                                        # 2,000 paid beats 1,750 in 2012
    assert r[1] == pytest.approx(2000 / 3750)
    assert r[2] == pytest.approx(1750 / (1876 - ep_2011))
    assert r[3] == pytest.approx(2000 / (365 + 90))            # X zone
    assert r[4] == pytest.approx(1750 / ep_a_total)            # A + V zones
    assert r[5] == "Thin data"           # 1,876 earned < the $200k-a-year credibility floor


def test_events_ranked_by_paid(built):
    con, _ = built
    events = con.execute("""SELECT flood_event, sum(paid_total) FROM mart_events
                            WHERE state = 'NY' GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    assert [e[0] for e in events] == ["Hurricane Ida", "Hurricane Sandy", "Hurricane Irene"]
    assert events[1][1] == pytest.approx(1850)


def test_exports_written(built, tmp_path):
    _, summary = built
    out = tmp_path / "out" / "tableau"
    for name, n in summary["exports"].items():
        assert (out / name).exists()
        # the fixture spans 3 years, so no county has a full 5-year window to rank
        assert n == 0 if name == "county_rank.csv" else n > 0, name


def test_priority_rule(built_low_floor):
    con, _ = built_low_floor
    pr = dict(con.execute("SELECT county_fips, priority FROM mart_county_gap").fetchall())
    # Queens: loss ratio 3750 / 1876 = 200% and 310,339 structures without NFIP
    assert pr[QUEENS] == "1. Mitigate and expand coverage"
    # Albany: loss ratio 300 / 1096 = 27% and 9,900 structures without NFIP
    assert pr[ALBANY] == "4. Monitor"


def test_priority_tier_2_when_gap_is_small(tmp_path, raw_dir, monkeypatch):
    import pipeline.build as b
    from tests.conftest import _build
    monkeypatch.setattr(b, "MIN_EARNED_PREMIUM_PER_YEAR", 100)
    monkeypatch.setattr(b, "MIN_UNINSURED_STRUCTURES", 400_000)   # above Queens' 310,339
    con, _ = _build(tmp_path, raw_dir)
    pr = dict(con.execute("SELECT county_fips, priority FROM mart_county_gap").fetchall())
    con.close()
    assert pr[QUEENS] == "2. Mitigate"


def test_cancellation_split(built):
    from pipeline.report import cancellation_split
    con, summary = built
    split = cancellation_split(con, "NY", 2010, 2012, summary["params"]["max_term_days"])
    # P12 is a flat cancellation: all 500 of its premium falls in 2011-2012 and none is earned
    assert split["flat"] == pytest.approx((500, 0))
    # P11 is cancelled after 90 of 365 days: 365 ignoring cancellation, 90 earned
    assert split["mid_term"] == pytest.approx((365, 90))
    # with the rule, the split adds back up to the mart's earned premium
    ep = one(con, """SELECT sum(earned_premium) FROM mart_loss_ratio
                     WHERE state = 'NY' AND county_fips = 'ALL' AND zone = 'ALL'""")
    assert sum(v[1] for v in split.values()) == pytest.approx(ep)


def test_report_runs_on_fixture(built_low_floor):
    from pipeline.report import build_report
    con, summary = built_low_floor
    text = build_report(con, summary, "NY")
    assert "Loss ratio" in text and "Priority tiers" in text
    assert "1. Mitigate and expand coverage" in text        # Queens, with the low floor


def test_summary_rounding_is_stable():
    from datetime import date
    from decimal import Decimal
    from pipeline.build import tidy
    # two sums of the same numbers in a different order can differ in the last digits
    a, b = 1.7702192362926912, 1.7702192362926914
    assert a != b and tidy(a) == tidy(b)
    assert tidy({"x": [Decimal("31305328.969210867")], "d": date(2026, 1, 2)}) == {
        "x": [31305328.97], "d": "2026-01-02"}
