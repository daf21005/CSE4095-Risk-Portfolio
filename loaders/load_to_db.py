#!/usr/bin/env python3
"""
load_to_db.py - put the S&P 500 snapshot into the team_risk tables.

Step 1 (optional, --pull): pull fresh S&P 500 data from Yahoo Finance by running
        build_pilot_dataset.py, which writes data/pilot_metrics.csv.
Step 2: read data/pilot_metrics.csv and upsert it into
        company, dividend_metrics, risk_metrics and daily_metrics,
        all stamped with one as_of_date, so every stock comes from the same snapshot.

Usage, from the repo root:
    python loaders/load_to_db.py --as-of 2026-11-16        # load the CSV you already have
    python loaders/load_to_db.py --pull                    # fresh Yahoo pull (about 20 minutes), then load

Safe to rerun: rows are upserted by (ticker, as_of_date). Missing values go in as NULL, never 0.
"""
import argparse
import math
import os
import sys
from datetime import date

import pandas as pd
from sqlalchemy import text

from db import get_engine

CHUNK = 200


def py(v):
    """NaN / empty -> None, numpy numbers -> plain Python numbers."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, str) and v.strip() == "":
        return None
    return v.item() if hasattr(v, "item") else v


def dec(v, digits, scale):
    """A number that fits DECIMAL(digits, scale), else None (so one odd value cannot break the load)."""
    v = py(v)
    if v is None:
        return None
    v = float(v)
    if not math.isfinite(v) or abs(v) >= 10 ** (digits - scale):
        return None
    return round(v, scale)


def whole(v):
    v = py(v)
    return None if v is None else int(v)


def run_many(conn, sql, rows):
    for i in range(0, len(rows), CHUNK):
        conn.execute(text(sql), rows[i:i + CHUNK])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/pilot_metrics.csv")
    ap.add_argument("--as-of", default=date.today().isoformat(),
                    help="date of the snapshot, YYYY-MM-DD (default: today)")
    ap.add_argument("--pull", action="store_true", help="pull fresh Yahoo data first")
    args = ap.parse_args()

    if args.pull:
        import build_pilot_dataset          # lives next to this file in loaders/
        outdir = os.path.dirname(args.csv) or "."
        code = build_pilot_dataset.main(["--outdir", outdir])
        if code:
            return code

    df = pd.read_csv(args.csv)
    df = df[df["error"].isna() | (df["error"] == "")]          # skip tickers that failed to fetch
    df = df[df["ticker"].notna()]
    as_of = args.as_of
    print(f"Loading {len(df)} tickers into team_risk with as_of_date = {as_of}")

    company, dividend, risk, daily = [], [], [], []
    for r in df.to_dict("records"):
        t = r["ticker"]
        y, y5 = py(r.get("dividend_yield")), py(r.get("five_year_avg_dividend_yield"))
        vs5 = (y / y5) if (y is not None and y5) else None
        name = py(r.get("company_name"))
        company.append({"t": t, "sector": py(r.get("sector")), "name": str(name)[:50] if name else None})
        dividend.append({
            "t": t, "d": as_of,
            "rate": dec(r.get("dividend_rate"), 12, 4),
            "yld": dec(y, 10, 6),
            "y5": dec(y5, 10, 6),
            "vs5": dec(vs5, 10, 4),
            "payout": dec(r.get("payout_ratio"), 12, 4),
            "exdiv": py(r.get("ex_dividend_date")),
            "shares": whole(r.get("shares_outstanding")),
            "cover": dec(r.get("fcf_dividend_coverage"), 14, 4),
        })
        risk.append({
            "t": t, "d": as_of,
            "vol": dec(r.get("volatility_1y"), 10, 6),
            "mdd": dec(r.get("max_drawdown_1y"), 10, 6),
            "de": dec(r.get("debt_to_equity"), 12, 4),
            "cr": dec(r.get("current_ratio"), 10, 4),
            "fcf": whole(r.get("free_cashflow")),
            "gov": whole(r.get("governance_overall_risk")),
            "days": whole(r.get("price_days")),
        })
        daily.append({
            "t": t, "d": as_of,
            "price": dec(r.get("price"), 19, 4),
            "tpe": dec(r.get("trailing_pe"), 10, 4),
            "fpe": dec(r.get("forward_pe"), 10, 4),
            "beta": dec(r.get("beta"), 10, 4),
        })

    engine = get_engine()
    with engine.begin() as conn:                      # one transaction: all tables load or none do
        run_many(conn, """
            INSERT INTO company (Ticker, Comp_Name, Sector) VALUES (:t, :name, :sector)
            ON DUPLICATE KEY UPDATE Comp_Name = COALESCE(VALUES(Comp_Name), Comp_Name),
                                    Sector = VALUES(Sector)""", company)

        run_many(conn, """
            INSERT INTO dividend_metrics
              (ticker, as_of_date, dividend_rate, dividend_yield, five_year_avg_dividend_yield,
               yield_vs_5y_avg, payout_ratio, ex_dividend_date, shares_outstanding, fcf_dividend_coverage)
            VALUES (:t, :d, :rate, :yld, :y5, :vs5, :payout, :exdiv, :shares, :cover)
            ON DUPLICATE KEY UPDATE
              dividend_rate = VALUES(dividend_rate), dividend_yield = VALUES(dividend_yield),
              five_year_avg_dividend_yield = VALUES(five_year_avg_dividend_yield),
              yield_vs_5y_avg = VALUES(yield_vs_5y_avg), payout_ratio = VALUES(payout_ratio),
              ex_dividend_date = VALUES(ex_dividend_date), shares_outstanding = VALUES(shares_outstanding),
              fcf_dividend_coverage = VALUES(fcf_dividend_coverage)""", dividend)

        run_many(conn, """
            INSERT INTO risk_metrics
              (ticker, as_of_date, volatility_1y, max_drawdown_1y, debt_to_equity, current_ratio,
               free_cashflow, governance_overall_risk, price_days)
            VALUES (:t, :d, :vol, :mdd, :de, :cr, :fcf, :gov, :days)
            ON DUPLICATE KEY UPDATE
              volatility_1y = VALUES(volatility_1y), max_drawdown_1y = VALUES(max_drawdown_1y),
              debt_to_equity = VALUES(debt_to_equity), current_ratio = VALUES(current_ratio),
              free_cashflow = VALUES(free_cashflow),
              governance_overall_risk = VALUES(governance_overall_risk), price_days = VALUES(price_days)""", risk)

        run_many(conn, """
            INSERT INTO daily_metrics (ticker, date, current_price, trailing_pe, forward_pe, beta)
            VALUES (:t, :d, :price, :tpe, :fpe, :beta)
            ON DUPLICATE KEY UPDATE
              current_price = VALUES(current_price), trailing_pe = VALUES(trailing_pe),
              forward_pe = VALUES(forward_pe), beta = VALUES(beta)""", daily)

        counts = {
            name: conn.execute(text(f"SELECT COUNT(*) FROM {name} WHERE {col} = :d"), {"d": as_of}).scalar()
            for name, col in [("dividend_metrics", "as_of_date"), ("risk_metrics", "as_of_date"),
                              ("daily_metrics", "date")]
        }
        counts["company (all rows)"] = conn.execute(text("SELECT COUNT(*) FROM company")).scalar()

    print("Done. Rows in the database for this snapshot:")
    for name, n in counts.items():
        print(f"  {name:22} {n}")
    print("\nNext: python scoring/demo_rank.py --risk Low --sector Technology")
    return 0


if __name__ == "__main__":
    sys.exit(main())
