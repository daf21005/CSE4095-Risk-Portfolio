#!/usr/bin/env python3
"""
demo_rank.py - score every dividend stock from the team_risk tables, then show the
top picks for one risk tolerance and one sector.

What it does, in order:
  1. READ    dividend_metrics + risk_metrics + daily_metrics + company for one as_of_date
  2. SCORE   z-score each metric within its sector, flip where lower is better,
             blend into safety and income scores, label Low / Medium / High
  3. WRITE   the results into the scores table (what the agent will read)
  4. QUERY   the scores table for the risk level and sector you asked for

Usage, from the repo root (after loaders/load_to_db.py has filled the tables):
    python scoring/demo_rank.py --risk Low --sector Technology
    python scoring/demo_rank.py --risk Low --sector Healthcare --top 10
    python scoring/demo_rank.py --risk Low --sector Technology --read-only   # skip steps 2-3

This is a PROTOTYPE of our scoring idea (score_version proto-v1), not the final scorer.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
from sqlalchemy import text

# let this file import loaders/db.py when run from the repo root
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "loaders"))
from db import get_engine  # noqa: E402

SCORE_VERSION = "proto-v1"
SAFETY = {"volatility_1y": "lower", "beta": "lower", "debt_to_equity": "lower"}
INCOME = {"dividend_yield": "higher", "fcf_dividend_coverage": "higher"}
W_SAFETY, W_INCOME = 0.6, 0.4        # team decision: how much safety vs income counts
MIN_COVERAGE_FOR_LOW = 1.0           # guardrail: free cash flow must cover the dividend
Z_CAP = 3.0                          # cap extreme z-scores so one outlier cannot dominate
LABELS = {0: "High", 1: "Medium", 2: "Low"}   # worst third, middle third, best third

INPUT_SQL = """
SELECT d.ticker, c.Sector AS sector,
       d.dividend_yield, d.payout_ratio, d.fcf_dividend_coverage,
       r.volatility_1y, r.debt_to_equity, r.free_cashflow, m.beta
FROM dividend_metrics d
JOIN risk_metrics r  ON r.ticker = d.ticker AND r.as_of_date = d.as_of_date
LEFT JOIN company c  ON c.Ticker = d.ticker
LEFT JOIN daily_metrics m ON m.ticker = d.ticker AND m.date = d.as_of_date
WHERE d.as_of_date = :d AND d.dividend_rate > 0 AND c.Sector IS NOT NULL
"""

RESULT_SQL = """
SELECT s.ticker, s.sector, s.risk_level, s.income_composite, s.partial_data,
       d.dividend_yield, d.fcf_dividend_coverage, m.beta, r.debt_to_equity, r.volatility_1y
FROM scores s
JOIN dividend_metrics d ON d.ticker = s.ticker AND d.as_of_date = s.as_of_date
JOIN risk_metrics r     ON r.ticker = s.ticker AND r.as_of_date = s.as_of_date
LEFT JOIN daily_metrics m ON m.ticker = s.ticker AND m.date = s.as_of_date
WHERE s.as_of_date = :d AND LOWER(s.sector) = LOWER(:sector) AND s.risk_level = :risk
ORDER BY s.income_composite DESC
LIMIT :n
"""


# ---------------------------------------------------------------------------
# step 2: scoring
# ---------------------------------------------------------------------------
def zscore_capped(s: pd.Series) -> pd.Series:
    """How many 'typical steps' each value is from the sector average, capped at +/-3."""
    std = s.std(ddof=0)
    if not std or std != std:                      # all equal, or all missing
        return s * 0
    return ((s - s.mean()) / std).clip(-Z_CAP, Z_CAP)


def tertile(s: pd.Series) -> pd.Series:
    """0 = worst third, 1 = middle, 2 = best third. NaN stays NaN."""
    out = pd.Series(np.nan, index=s.index)
    ok = s.notna()
    if ok.sum() >= 3:
        out[ok] = pd.qcut(s[ok].rank(method="first"), 3, labels=False)
    return out


def score_all(df: pd.DataFrame, as_of: str) -> pd.DataFrame:
    df = df.copy()
    metrics = {**SAFETY, **INCOME}
    for col in metrics:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["payout_ratio"] = pd.to_numeric(df["payout_ratio"], errors="coerce")
    df["free_cashflow"] = pd.to_numeric(df["free_cashflow"], errors="coerce")

    # step 1-3: z-score inside each sector, flip where lower is better
    for col, better in metrics.items():
        z = df.groupby("sector")[col].transform(zscore_capped)
        df["z_" + col] = -z if better == "lower" else z
    df["safety_composite"] = df[["z_" + c for c in SAFETY]].mean(axis=1, skipna=True)
    df["income_composite"] = df[["z_" + c for c in INCOME]].mean(axis=1, skipna=True)
    df["score"] = W_SAFETY * df["safety_composite"] + W_INCOME * df["income_composite"]

    # flags: NULL when unknown, never 0 by default
    df["flag_pays_dividend"] = 1
    df["flag_payout_ok"] = ((df["payout_ratio"] > 0) & (df["payout_ratio"] <= 1)).astype("Int64").where(df["payout_ratio"].notna())
    df["flag_fcf_positive"] = (df["free_cashflow"] > 0).astype("Int64").where(df["free_cashflow"].notna())
    df["flag_fcf_covers_dividend"] = (df["fcf_dividend_coverage"] >= MIN_COVERAGE_FOR_LOW).astype("Int64").where(
        df["fcf_dividend_coverage"].notna())
    df["metrics_used"] = df[list(metrics)].notna().sum(axis=1)
    df["flag_data_complete"] = (df["metrics_used"] == len(metrics)).astype(int)
    df["partial_data"] = 1 - df["flag_data_complete"]            # flagged, never dropped or zero-filled
    df["safety_flags_passed"] = df[["flag_payout_ok", "flag_fcf_positive", "flag_fcf_covers_dividend"]].fillna(0).sum(axis=1)

    # step 4: label within sector, then apply the guardrail
    t = df.groupby("sector")["score"].transform(tertile)
    df["risk_level"] = t.map(LABELS).fillna("Unknown")
    low_but_uncovered = (df["risk_level"] == "Low") & (df["flag_fcf_covers_dividend"] != 1)
    df.loc[low_but_uncovered, "risk_level"] = "Medium"

    df["sector_rank"] = df.groupby("sector")["safety_composite"].rank(ascending=False, method="min")
    df["as_of_date"] = as_of
    df["score_version"] = SCORE_VERSION
    return df


SCORE_COLS = [
    "ticker", "as_of_date", "sector", "flag_pays_dividend", "flag_payout_ok", "flag_fcf_positive",
    "flag_fcf_covers_dividend", "flag_data_complete", "safety_flags_passed",
    "z_volatility_1y", "z_beta", "z_debt_to_equity", "z_dividend_yield", "z_fcf_dividend_coverage",
    "safety_composite", "income_composite", "risk_level", "sector_rank", "partial_data",
    "metrics_used", "score_version",
]
# the scores table names two of these columns a little differently
RENAME = {"z_volatility_1y": "z_volatility", "z_fcf_dividend_coverage": "z_fcf_coverage"}


def write_scores(conn, scored: pd.DataFrame) -> None:
    out = scored[SCORE_COLS].rename(columns=RENAME)
    cols = list(out.columns)
    out = out.astype(object).where(out.notna(), None)
    rows = []
    for rec in out.to_dict("records"):
        rows.append({k: (v.item() if hasattr(v, "item") else v) for k, v in rec.items()})
    col_list = ", ".join(cols)
    placeholders = ", ".join(f":{c}" for c in cols)
    updates = ", ".join(f"{c} = VALUES({c})" for c in cols if c not in ("ticker", "as_of_date"))
    sql = f"INSERT INTO scores ({col_list}) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {updates}"
    for i in range(0, len(rows), 200):
        conn.execute(text(sql), rows[i:i + 200])


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--risk", required=True, choices=["Low", "Medium", "High"])
    ap.add_argument("--sector", required=True, help='e.g. "Technology", "Healthcare"')
    ap.add_argument("--as-of", help="snapshot date YYYY-MM-DD (default: latest loaded)")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--read-only", action="store_true", help="skip scoring; only read the scores table")
    args = ap.parse_args()

    engine = get_engine()
    with engine.begin() as conn:
        as_of = args.as_of
        if not as_of:
            latest = conn.execute(text("SELECT MAX(as_of_date) FROM dividend_metrics")).scalar()
            if latest is None:
                raise SystemExit("dividend_metrics is empty. Run loaders/load_to_db.py first.")
            as_of = str(latest)

        if not args.read_only:
            df = pd.read_sql(text(INPUT_SQL), conn, params={"d": as_of})
            if df.empty:
                raise SystemExit(f"No dividend payers found for {as_of}. Check loaders/load_to_db.py ran.")
            scored = score_all(df, as_of)
            write_scores(conn, scored)
            print(f"Scored {len(scored)} dividend payers across {scored['sector'].nunique()} sectors "
                  f"and wrote them to the scores table (as of {as_of}).")

        picks = pd.read_sql(text(RESULT_SQL), conn,
                            params={"d": as_of, "sector": args.sector, "risk": args.risk, "n": args.top})
        peers = conn.execute(text("SELECT COUNT(*), SUM(partial_data) FROM scores "
                                  "WHERE as_of_date = :d AND LOWER(sector) = LOWER(:s)"),
                             {"d": as_of, "s": args.sector}).one()
        if not peers[0]:
            sectors = [r[0] for r in conn.execute(text(
                "SELECT DISTINCT sector FROM scores WHERE as_of_date = :d ORDER BY 1"), {"d": as_of})]
            raise SystemExit(f"No scores for sector '{args.sector}'. Sectors: {', '.join(sectors)}")

    print(f"\nSector: {args.sector}   Risk tolerance: {args.risk}   Snapshot as of: {as_of}")
    print(f"Peers scored: {peers[0]}   Partial data: {int(peers[1] or 0)}\n")

    if picks.empty:
        print("No stocks matched that risk level in this sector.")
        return
    show = picks.copy()
    for c in ["dividend_yield", "fcf_dividend_coverage", "beta", "debt_to_equity", "volatility_1y", "income_composite"]:
        show[c] = pd.to_numeric(show[c], errors="coerce")
    show["dividend_yield"] = (show["dividend_yield"] * 100).round(1).astype(str) + "%"
    show["volatility_1y"] = (show["volatility_1y"] * 100).round(1).astype(str) + "%"
    for c in ["fcf_dividend_coverage", "beta", "debt_to_equity", "income_composite"]:
        show[c] = show[c].round(2)
    show["partial_data"] = show["partial_data"].astype(bool)
    show = show[["ticker", "dividend_yield", "fcf_dividend_coverage", "beta", "debt_to_equity",
                 "volatility_1y", "income_composite", "partial_data"]]
    show.columns = ["Ticker", "Yield", "FCF cover", "Beta", "Debt/Eq", "Volat.", "Income score", "Partial?"]
    print(show.to_string(index=False))
    print("\nLow means low compared with this sector's peers. The user makes the final decision.")


if __name__ == "__main__":
    main()
