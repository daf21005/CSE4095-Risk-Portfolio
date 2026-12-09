# Run log and how to run the code

This file records what was actually run for the Risk/Dividend project and how to repeat it.
Counts below are the real output from the team's Google Cloud Shell runs.

## What each script does

| File | What it does |
|---|---|
| `sql/01_create_tables.sql`, `sql/02_create_new_tables.sql` | Create the `team_risk` tables. Run 01 first, then 02. |
| `loaders/coverage_check.py` | Checks which Yahoo Finance fields exist for the S&P 500. |
| `loaders/build_pilot_dataset.py` | Pulls the S&P 500 from Yahoo Finance and writes `data/pilot_metrics.csv` (uses `price_metrics.py` for volatility and drawdown). |
| `loaders/price_metrics.py` | Computes `volatility_1y` and `max_drawdown_1y` from daily closes. |
| `loaders/db.py` | Shared database connection (Cloud SQL or a local database), read from environment variables. |
| `loaders/load_to_db.py` | Loads `pilot_metrics.csv` into `company`, `dividend_metrics`, `risk_metrics`, `daily_metrics`. This is the loader used for the showcase run. |
| `loaders/mysql_load.py` | Alternative loader (mysql-connector). Also loads `sector` percentages and `daily_price`. Reads `DB_PASSWORD`. |
| `loaders/export_daily_prices.py` | Exports one year of daily prices for `daily_price`. Written, not run. |
| `scoring/demo_rank.py` | Reads the tables, scores every sector, writes `scores`, then shows the top picks for a risk level and sector. This produced the showcase output. |
| `scoring/prototype_scorer.py` | The team's original prototype scorer (a function on a DataFrame). Does not write to the database. |

## Order to run

```
# 1. Tables (once), from a MySQL client connected to team_risk
source sql/01_create_tables.sql;
source sql/02_create_new_tables.sql;

# 2. Install packages
pip install -r requirements.txt

# 3. Pull the S&P 500 from Yahoo (about 20 minutes; --resume continues an interrupted run)
python loaders/build_pilot_dataset.py

# 4. Database settings (see .env.example). In Google Cloud Shell:
export DB_INSTANCE='project:region:instance'
export DB_USER=...
export DB_PASS='...'
export DB_NAME=team_risk

# 5. Load the CSV, then score and rank
python loaders/load_to_db.py --csv data/pilot_metrics.csv
python scoring/demo_rank.py --risk Low --sector Technology
```

Never put passwords in code or commit `.env`.

## What was run (Google Cloud Shell, Nov 18, 2026 evening)

- **Pull:** 503 tickers fetched, 0 errors, 402 pay a dividend, across 11 sectors.
- **Load** (`load_to_db.py`, `as_of_date` = 2026-11-19, which is the Cloud Shell clock in UTC):

  | Table | Rows |
  |---|---|
  | dividend_metrics | 503 |
  | risk_metrics | 503 |
  | daily_metrics | 503 |
  | company | 503 |

- **Scoring** (`demo_rank.py`): 402 dividend payers scored across 11 sectors and written to `scores`.
- **Output** for `--risk Low --sector Technology` (47 peers, 4 with partial data):

  | Ticker | Yield | FCF cover | Beta | Debt/Eq | Volat. | Income score | Partial? |
  |---|---|---|---|---|---|---|---|
  | FIS | 6.4% | 2.55 | 0.85 | 1.28 | 42.9% | 1.34 | No |
  | HPQ | 4.2% | 3.13 | 1.21 | n/a | 46.8% | 1.00 | Yes |
  | PAYX | 4.2% | 1.11 | 0.80 | 1.25 | 31.2% | 0.87 | No |
  | ACN | 2.9% | 2.64 | 1.00 | 0.40 | 50.5% | 0.42 | No |
  | ADP | 2.5% | 2.15 | 0.79 | 1.10 | 28.1% | 0.23 | No |
  | CTSH | 2.2% | 3.52 | 0.83 | 0.14 | 43.7% | 0.21 | No |
  | BR | 2.3% | 2.73 | 0.90 | 1.39 | 30.4% | 0.20 | No |
  | INTU | 1.7% | 4.31 | 0.92 | 0.44 | 51.6% | 0.06 | No |
  | FTV | 0.4% | 11.79 | 0.94 | 0.60 | 27.8% | -0.03 | No |
  | LDOS | 1.3% | 4.94 | 0.54 | 1.26 | 36.1% | -0.06 | No |

## Not done

- `daily_price` (the `export_daily_prices.py` and `mysql_load.py` price loading) was not run.
- `security` / FIGI population was not part of this workstream.
- The agent is not included in this package.

## Known limits and open decisions

- **Two scorers, two methods.** `scoring/demo_rank.py` blends safety (60%) and income (40%) into one
  score and labels each sector in thirds, and a stock labeled Low also needs free cash flow covering
  its dividend. `scoring/prototype_scorer.py` labels from the safety composite alone and weights
  volatility, beta and debt-to-equity 40/30/30. They give different labels: for example FIS and HPQ
  are Low in `demo_rank.py` but Medium in `prototype_scorer.py`. The showcase slides describe the
  `demo_rank.py` method. The team should pick one before treating the labels as final.
- **Low is relative to the sector.** A Low-labeled technology stock can still be volatile
  (ACN and INTU are above 50% volatility in the output above).
- **Payout ratio above 100%** is flagged (`flag_payout_ok`) but does not block a Low label. Whether it
  should, and whether REITs need an exception, is an open decision.
- **Snapshot, not live.** Every result carries its `as_of_date`.
- The 60/40 weights are a prototype choice, not a finished team decision.
