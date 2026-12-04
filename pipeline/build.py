"""Build the DuckDB database and the Tableau extracts from the raw files.

Usage:
    python -m pipeline.build            # New York (default)
    python -m pipeline.build NY NJ CT   # must match the states you downloaded

Runs sql/00_*.sql ... sql/08_*.sql in order, checks the results reconcile,
and writes CSVs to outputs/tableau/ plus outputs/build_summary.json.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from pipeline import config

# Analysis settings, with the reasoning in the README ("Method").
FIRST_FULL_YEAR = 2010         # policies file starts 2009-01-01: 2009 earned premium is incomplete
MAX_TERM_DAYS = 3 * 366        # longest legitimate term (3-year policies)
MIN_EARNED_PREMIUM_PER_YEAR = 200_000   # credibility: $1M over a 5-year window, $3.2M over 16
MIN_UNINSURED_STRUCTURES = 100_000      # "large protection gap" in the priority rule
N_TOP_EVENTS = 10


def render(sql: str, params: dict) -> str:
    """Fill {name} placeholders; fail if any are left unfilled."""
    for key, value in params.items():
        sql = sql.replace("{" + key + "}", str(value))
    leftover = re.findall(r"\{[a-z0-9_]+\}", sql)
    if leftover:
        raise ValueError(f"Unfilled placeholder(s): {sorted(set(leftover))}")
    return sql


def tidy(value):
    """Round floats to 10 significant digits. DuckDB sums in parallel, so the last
    digits of a float total can change between identical runs; rounding keeps the
    summary file byte-identical when the data has not changed."""
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
        return float(f"{value:.10g}")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [tidy(v) for v in value]
    return value


def run_file(con, path: Path, params: dict) -> None:
    con.execute(render(path.read_text(), params))


def scalar(con, sql: str):
    return con.execute(sql).fetchone()[0]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(f"Data check failed: {message}")


def export(con, table: str, path: Path, where: str = "", order: str = "") -> int:
    """CSV export with floats rounded so files stay small and diff cleanly."""
    cols = con.execute(f"DESCRIBE {table}").fetchall()
    exprs = []
    for name, ctype, *_ in cols:
        if ctype in ("DOUBLE", "FLOAT") or ctype.startswith("DECIMAL"):
            digits = 6 if any(k in name for k in ("ratio", "share", "rate", "yoy", "change",
                                                  "_to_")) else 2
            # "+ 0.0" turns -0.0 into 0.0 so rebuilds produce identical files
            exprs.append(f"round({name}, {digits}) + 0.0 AS {name}")
        else:
            exprs.append(name)
    sql = f"SELECT {', '.join(exprs)} FROM {table} {where} {order}"
    con.execute(f"COPY ({sql}) TO '{path.as_posix()}' (HEADER, DELIMITER ',')")
    return scalar(con, f"SELECT count(*) FROM ({sql})")


def build(states: list[str], db_path: Path = config.DB_PATH,
          out_dir: Path = config.TABLEAU_DIR, raw_dir: Path | None = None,
          end_year: int | None = None) -> dict:
    raw_dir = raw_dir or config.RAW_DIR
    files = {
        "claims_file": raw_dir / config.raw_file(config.CLAIMS, states).name,
        "policies_file": raw_dir / config.raw_file(config.POLICIES, states).name,
        "penetration_file": raw_dir / config.PENETRATION_FILE.name,
    }
    for f in files.values():
        if not f.exists():
            raise FileNotFoundError(f"{f} not found. Run: python -m pipeline.download {' '.join(states)}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    params = {k: v.as_posix() for k, v in files.items()}
    params.update(max_term_days=MAX_TERM_DAYS,
                  min_earned_premium_per_year=MIN_EARNED_PREMIUM_PER_YEAR,
                  min_earned_premium_5y=5 * MIN_EARNED_PREMIUM_PER_YEAR,
                  min_uninsured_structures=MIN_UNINSURED_STRUCTURES,
                  n_top_events=N_TOP_EVENTS, start_year=FIRST_FULL_YEAR)

    sql_files = sorted(config.SQL_DIR.glob("*.sql"))
    staging, marts = sql_files[:3], sql_files[3:]
    for path in staging:
        run_file(con, path, params)

    # Last complete calendar year in BOTH files (claims and policies).
    data_end = scalar(con, """
        SELECT least((SELECT max(date_of_loss) FROM stg_claims),
                     (SELECT max(eff_date) FROM stg_policies),
                     current_date)""")
    params["end_year"] = end_year or data_end.year - 1
    for path in marts:
        run_file(con, path, params)

    summary = checks(con, params, raw_dir)
    exports = {
        "county_zone_year.csv": ("v_export_loss_ratio", "", "ORDER BY state, county_fips, zone, year"),
        "county_rank.csv": ("v_export_rank", "", "ORDER BY state, year, rank_loss_ratio_5y NULLS LAST"),
        "county_gap.csv": ("mart_county_gap", "", "ORDER BY state, rank_paid_full"),
        "events.csv": ("v_export_events", "", "ORDER BY state, flood_event, county_fips, zone"),
        "dim_zone.csv": ("dim_zone", "", "ORDER BY zone"),
    }
    summary["exports"] = {}
    for name, (table, where, order) in exports.items():
        summary["exports"][name] = export(con, table, out_dir / name, where, order)
    con.close()

    summary = tidy(summary)
    summary_path = out_dir.parent / "build_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2))
    manifest = raw_dir / config.MANIFEST_FILE.name
    if manifest.exists():   # keep provenance (counts, ids, hashes) next to the outputs
        (out_dir.parent / "manifest.json").write_text(manifest.read_text())
    return summary


def checks(con, params: dict, raw_dir: Path) -> dict:
    s = {"params": {k: v for k, v in params.items() if not k.endswith("_file")}}
    s["raw_rows"] = {t: scalar(con, f"SELECT count(*) FROM {t}")
                     for t in ("raw_claims", "raw_policies", "raw_penetration")}

    manifest_path = raw_dir / config.MANIFEST_FILE.name
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        s["manifest"] = {f["file"]: f["rows"] for f in manifest["files"]}
        prefixes = {"nfip_claims_": "raw_claims", "nfip_policies_": "raw_policies",
                    "nfip_penetration_": "raw_penetration"}
        for f in manifest["files"]:
            table = next(t for p, t in prefixes.items() if f["file"].startswith(p))
            check(s["raw_rows"][table] == f["rows"], f"{table} rows differ from manifest")

    check(scalar(con, "SELECT count(*) = count(DISTINCT claim_id) FROM stg_claims"),
          "duplicate claim ids")
    check(scalar(con, "SELECT count(*) = count(DISTINCT policy_record_id) FROM stg_policies"),
          "duplicate policy record ids")

    # Earned premium must add back up, term by term, to premium x (days covered / term days),
    # computed here without the calendar-year split.
    expected_earned, total_earned = con.execute(f"""
        SELECT
          (SELECT sum(premium * date_diff('day', eff_date, cover_end) / term_days)
             FROM stg_policy_terms
            WHERE term_days > 0 AND term_days <= {params['max_term_days']}
              AND cover_end > eff_date AND premium IS NOT NULL),
          (SELECT sum(earned_premium) FROM fct_premium)""").fetchone()
    expected_earned, total_earned = float(expected_earned), float(total_earned)
    check(abs(expected_earned - total_earned) <= 1e-6 * abs(expected_earned),
          "earned premium does not reconcile to the policy terms")

    # Mart totals must equal the fact tables inside the analysis window.
    window = f"year BETWEEN {params['start_year']} AND {params['end_year']}"
    for col, fact in (("paid_total", "fct_claims"), ("earned_premium", "fct_premium")):
        mart = float(scalar(con, f"SELECT sum({col}) FROM mart_loss_ratio "
                                 f"WHERE county_fips = 'ALL' AND zone = 'ALL' AND {window}"))
        raw = float(scalar(con, f"SELECT sum({col}) FROM {fact} WHERE {window}"))
        check(abs(mart - raw) <= 1e-6 * max(abs(raw), 1), f"mart {col} != {fact}")
        # zone rows and county rows must each add up to the state total
        for dim in ("zone", "county_fips"):
            other = "county_fips" if dim == "zone" else "zone"
            parts = float(scalar(con, f"SELECT sum({col}) FROM mart_loss_ratio "
                                      f"WHERE {other} = 'ALL' AND {dim} <> 'ALL' AND {window}"))
            check(abs(parts - mart) <= 1e-6 * max(abs(mart), 1), f"{dim} rows do not sum to total")

    s["dq_policy_exclusions"] = con.execute(
        "SELECT * FROM dq_policy_exclusions").fetchdf().to_dict("records")[0]
    s["unknown_county"] = con.execute("""
        SELECT (SELECT count(*) FROM stg_claims WHERE county_fips = 'UNKNOWN') AS claims,
               (SELECT count(*) FROM stg_policies WHERE county_fips = 'UNKNOWN') AS policies
    """).fetchdf().to_dict("records")[0]
    s["state_benchmarks"] = con.execute(
        "SELECT * FROM v_state_benchmarks ORDER BY state").fetchdf().to_dict("records")
    s["state_totals"] = con.execute(f"""
        SELECT state, sum(earned_premium) AS earned_premium, sum(paid_total) AS paid_total,
               sum(paid_total) / sum(earned_premium) AS loss_ratio
        FROM mart_loss_ratio WHERE county_fips = 'ALL' AND zone = 'ALL' AND {window}
        GROUP BY state ORDER BY state""").fetchdf().to_dict("records")
    return s


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("states", nargs="*", default=config.DEFAULT_STATES)
    ap.add_argument("--end-year", type=int, default=None,
                    help="last year to analyse (default: last complete year in the data)")
    args = ap.parse_args()
    summary = build([s.upper() for s in args.states], end_year=args.end_year)
    print(json.dumps({k: summary[k] for k in ("params", "raw_rows", "state_totals", "exports")},
                     indent=2, default=str))


if __name__ == "__main__":
    main()
