"""Static charts for the README, drawn from the built DuckDB database.

Usage:  python -m pipeline.figures            (after pipeline.build)
Writes PNGs to outputs/figures/ for the first state in the build.
"""

from __future__ import annotations

import json

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator, PercentFormatter  # noqa: E402

from pipeline import config  # noqa: E402

FIG_DIR = config.ROOT / "outputs" / "figures"
NYC = {"36005": "Bronx", "36047": "Brooklyn", "36061": "Manhattan",
       "36081": "Queens", "36085": "Staten Island"}

# Chart colors.
BLUE, ORANGE, GRAY = "#2a78d6", "#eb6834", "#b4b2ab"
INK, INK_2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e6e5e1", "#fcfcfb"

plt.rcParams.update({
    # DejaVu Sans ships with matplotlib, so CI renders the same layout as a laptop
    "font.family": "DejaVu Sans", "svg.hashsalt": "nfip", "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "axes.edgecolor": GRID,
    "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2, "text.color": INK,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.spines.top": False,
    "axes.spines.right": False, "font.size": 10, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.axisbelow": True,
})
PNG_META = {"Software": None}   # no version string in the file, so rebuilds are identical


def label(fips, name):
    return NYC.get(fips, name)


def pct_fmt(v, _):
    return f"{v:.0%}" if v >= 0.1 else f"{v:.1%}".replace(".0%", "%")


def statewide(con, state, start, end):
    df = con.execute("""
        SELECT year, loss_ratio, loss_ratio_5y FROM mart_loss_ratio
        WHERE state = ? AND county_fips = 'ALL' AND zone = 'ALL' ORDER BY year""",
                     [state]).fetchdf()
    peak = df.loc[df.loss_ratio.idxmax()]
    event = con.execute("""
        SELECT flood_event FROM stg_claims WHERE state = ? AND loss_year = ?
          AND flood_event IS NOT NULL GROUP BY 1 ORDER BY sum(paid_total) DESC LIMIT 1""",
                        [state, int(peak.year)]).fetchone()
    fig, ax = plt.subplots(figsize=(9, 4.2))
    # Points, not bars: on a log axis a bar's length from an arbitrary floor means nothing.
    ax.plot(df.year, df.loss_ratio, linestyle="none", marker="o", markersize=8, color=BLUE,
            label="Loss ratio, single year")
    ax.plot(df.year, df.loss_ratio_5y, color=ORANGE, linewidth=2, marker="o", markersize=5,
            label="Rolling 5-year loss ratio")
    ax.axhline(1.0, color=INK_2, linewidth=1)
    ax.text(df.year.max() + 0.45, 1.08, "100%: losses = premium", ha="right", va="bottom",
            color=INK_2, fontsize=8)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(pct_fmt))
    ax.set_xticks(df.year)
    ax.tick_params(axis="x", labelrotation=45)
    ax.set_ylabel("Paid losses / earned premium (log scale)")
    ax.set_title(f"{state}: NFIP loss ratio by year of loss, {start}-{end}")
    ax.legend(frameon=False, loc="upper right")
    name = event[0].replace("Hurricane ", "") if event else None
    ax.annotate(f"{int(peak.year)}{f' ({name})' if name else ''}: {peak.loss_ratio:,.0%}",
                (peak.year, peak.loss_ratio), xytext=(12, -2), textcoords="offset points",
                fontsize=9, color=INK, va="top")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "statewide_loss_ratio.png", dpi=160, metadata=PNG_META)
    plt.close(fig)


def county_rank(con, state, end, top_n=15):
    df = con.execute("""
        SELECT r.county_fips, p.county_name, r.loss_ratio_5y, r.rank_loss_ratio_5y
        FROM mart_county_rank r LEFT JOIN stg_penetration p USING (county_fips)
        WHERE r.state = ? AND r.year = ? AND r.is_credible
        ORDER BY r.rank_loss_ratio_5y, p.county_name LIMIT ?""", [state, end, top_n]).fetchdf()
    df = df.iloc[::-1]
    names = [label(f, n) for f, n in zip(df.county_fips, df.county_name)]
    fig, ax = plt.subplots(figsize=(8, 0.34 * len(df) + 1.4))
    ax.barh(names, df.loss_ratio_5y, color=BLUE, height=0.7, zorder=2)
    ax.axvline(1.0, color=INK_2, linewidth=1, zorder=1)
    ax.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.grid(axis="y", visible=False)
    for y, v in enumerate(df.loss_ratio_5y):
        ax.text(v + 0.02, y, f"{v:.0%}", va="center", fontsize=8, color=INK, zorder=3,
                bbox={"boxstyle": "square,pad=0.1", "facecolor": SURFACE, "edgecolor": "none"})
    ax.set_xlabel(f"5-year loss ratio, {end - 4}-{end}")
    ax.set_title(f"Rolling 5-year loss ratio, {end - 4}-{end}: top {len(df)} {state} counties")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "county_rank_5y.png", dpi=160, metadata=PNG_META)
    plt.close(fig)


def decision_map(con, state, start, end, min_without):
    """The decision rule's own axes: dollars of risk (loss ratio) vs the size of the gap."""
    df = con.execute("""
        SELECT county_fips, county_name, loss_ratio_full AS lr,
               res_structures_without_nfip AS wo, priority
        FROM mart_county_gap
        WHERE state = ? AND is_credible AND res_structures_without_nfip > 0
          AND loss_ratio_full > 0""", [state]).fetchdf()
    fig, ax = plt.subplots(figsize=(8.5, 5.4))
    tiers = [("1.", BLUE, "Tier 1: mitigate and expand coverage"),
             ("2.", ORANGE, "Tier 2: mitigate"),
             ("", GRAY, "Other credible counties")]
    done = df.priority.str.startswith("1.") | df.priority.str.startswith("2.")
    for prefix, color, lab in tiers:
        m = df.priority.str.startswith(prefix) if prefix else ~done
        ax.scatter(df.wo[m], df.lr[m], s=46, color=color, edgecolor=SURFACE, linewidth=1.5,
                   label=lab, zorder=3)
    show = done | df.county_fips.isin(list(NYC))
    # hand-placed labels where neighbors collide (FIPS -> offset in points)
    offsets = {"36119": (-8, 6), "36047": (6, -10), "36059": (6, 6), "36081": (-8, -12),
               "36087": (6, 3), "36065": (6, -9), "36031": (-8, 5), "36039": (6, 5),
               "36005": (-6, 5)}
    for _, r in df[show].iterrows():
        dx, dy = offsets.get(r.county_fips, (6, 3))
        ax.annotate(label(r.county_fips, r.county_name), (r.wo, r.lr), xytext=(dx, dy),
                    textcoords="offset points", fontsize=8, color=INK,
                    ha="right" if dx < 0 else "left")
    ax.axhline(1.0, color=INK_2, linewidth=1)
    ax.axvline(min_without, color=INK_2, linewidth=1)
    ax.set_xscale("log")
    ax.set_yscale("log")
    lo, hi = ax.get_xlim()
    ax.xaxis.set_major_locator(FixedLocator(
        [v for v in (10_000, 20_000, 50_000, 100_000, 200_000, 500_000) if lo <= v <= hi]))
    lo, hi = ax.get_ylim()
    ax.yaxis.set_major_locator(FixedLocator(
        [v for v in (0.01, 0.03, 0.1, 0.3, 1, 3, 10) if lo <= v <= hi]))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:,.0f}k"))
    ax.yaxis.set_major_formatter(FuncFormatter(pct_fmt))
    ax.text(min_without * 1.04, ax.get_ylim()[0] * 1.15, f"{min_without / 1000:,.0f}k",
            fontsize=8, color=INK_2)
    ax.text(ax.get_xlim()[0] * 1.05, 1.06, "100%: lost money", fontsize=8, color=INK_2)
    ax.set_xlabel("Residential structures without an NFIP contract (county-wide, log scale)")
    ax.set_ylabel(f"Loss ratio {start}-{end} (log scale)")
    ax.set_title(f"The decision rule: loss ratio vs protection gap, {state} counties")
    ax.legend(frameon=False, loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "decision_map.png", dpi=160, metadata=PNG_META)
    plt.close(fig)


def sandy_vs_ida(con, state):
    df = con.execute(f"""
        SELECT flood_event, sum(n_claims) AS n,
               sum(n_claims) FILTER (WHERE NOT is_sfha) / sum(n_claims) AS outside
        FROM v_export_events
        WHERE state = ? AND flood_event IN ('Hurricane Sandy', 'Hurricane Ida')
          AND county_fips IN ({','.join("'" + f + "'" for f in NYC)})
          AND zone IN ('A', 'V', 'X')
        GROUP BY 1 ORDER BY 1 DESC""", [state]).fetchdf()
    if df.empty:
        return
    fig, ax = plt.subplots(figsize=(7.5, 2.9))
    labels = [f"{e.replace('Hurricane ', '')} ({n:,.0f} claims)" for e, n in zip(df.flood_event, df.n)]
    ax.barh(labels, df.outside, color=BLUE, height=0.55, label="Outside the SFHA (X/B/C)")
    ax.barh(labels, 1 - df.outside, left=df.outside, color=GRAY, height=0.55,
            label="Inside the SFHA (A/V)")
    for y, v in enumerate(df.outside):
        ax.text(v - 0.01, y, f"{v:.0%}", ha="right", va="center", color="white",
                fontsize=10, fontweight="bold")
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.grid(visible=False)
    # figure-level title, so long y labels can't push it off the right edge
    fig.suptitle("NYC claims outside the mapped floodplain (SFHA): Sandy vs Ida",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2)
    fig.tight_layout(rect=(0, 0.06, 1, 0.93))
    fig.text(0.01, 0.02, "Five boroughs; claims with a reported flood zone (A, V or X/B/C).",
             fontsize=8, color=INK_2)
    fig.savefig(FIG_DIR / "sandy_vs_ida_nyc.png", dpi=160, metadata=PNG_META)
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    summary = json.loads((config.ROOT / "outputs" / "build_summary.json").read_text())
    p = summary["params"]
    state = summary["state_totals"][0]["state"]
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    statewide(con, state, p["start_year"], p["end_year"])
    county_rank(con, state, p["end_year"])
    decision_map(con, state, p["start_year"], p["end_year"], p["min_uninsured_structures"])
    if state == "NY":
        sandy_vs_ida(con, state)
    con.close()
    print(f"Figures -> {FIG_DIR}")


if __name__ == "__main__":
    main()
