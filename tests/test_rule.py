"""The decision rule (priority_tier macro in sql/00_load_raw.sql), case by case."""

import duckdb
import pytest

from pipeline import config
from pipeline.build import render


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    sql = (config.SQL_DIR / "00_load_raw.sql").read_text()
    macros = sql[sql.index("CREATE OR REPLACE MACRO priority_tier"):]   # macros only, no files
    c.execute(render(macros, {}))
    yield c
    c.close()


@pytest.mark.parametrize("credible, lr, without, freq, expected", [
    (False, 3.0, 500_000, 90, "Thin data"),
    (None, 3.0, 500_000, 90, "Thin data"),
    (True, 1.5, 150_000, 10, "1. Mitigate and expand coverage"),
    (True, 1.5, 100_000, 10, "1. Mitigate and expand coverage"),   # threshold is inclusive
    (True, 1.5, 99_999, 10, "2. Mitigate"),
    (True, 1.0, 150_000, 50, "3. Expand coverage"),                # exactly 100% is not a loss
    (True, 0.5, 150_000, 39, "4. Monitor"),                        # frequency below the state's
    (True, 0.5, 50_000, 90, "4. Monitor"),
    (True, 1.5, None, 90, "2. Mitigate"),                          # no penetration data
])
def test_priority_tier(con, credible, lr, without, freq, expected):
    got = con.execute("SELECT priority_tier(?, ?, ?, ?, 40, 100000)",
                      [credible, lr, without, freq]).fetchone()[0]
    assert got == expected
