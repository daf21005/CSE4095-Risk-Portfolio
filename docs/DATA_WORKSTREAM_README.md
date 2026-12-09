> **Note (added when merged into the repo):** this file was written by a teammate for a standalone
> package. Paths such as `scripts\...` refer to `loaders\...` in this repo, and `sql\...` is unchanged.
> What was actually run, with real counts, is in `RUN_LOG.md`.

# Risk & Dividend Portfolio Analytics — Data Workstream

This package prepares the data workstream deliverables from the six files supplied for the project. It contains the existing scorer and price-metric function, the two SQL schema files, a full-universe Yahoo field coverage checker, a one-year OHLCV exporter, and a MySQL CSV loader.

## What this part delivers

1. **Schema** — `sql/01_create_tables.sql` (existing project tables) and `sql/02_create_new_tables.sql` (`dividend_metrics`, `risk_metrics`, `scores`).
2. **Coverage evidence** — `scripts/coverage_check.py` generates `coverage_report.csv` (ticker-level fields and errors) and `coverage_summary.csv` (field availability overall and for dividend payers). It defaults to the current S&P 500 list; use `--pause 2` or higher to reduce rate limits.
3. **Fundamental + risk metrics** — `scripts/build_pilot_dataset.py` downloads Yahoo Finance info and one year of prices, calculates annualized volatility and max drawdown, and writes `data/pilot_metrics.csv`. It uses the source script's conventions: yields and debt/equity converted from Yahoo percent-style values to fractions; payout ratio remains a fraction; missing values remain blank/NULL; ex-dividend Unix timestamps are converted to UTC dates.
4. **Daily price history** — `scripts/export_daily_prices.py` downloads one year of OHLCV plus `Adj Close` with `auto_adjust=False` and writes `data/daily_prices.csv`.
5. **Database load** — `scripts/mysql_load.py` upserts reference sector/company rows, dividend metrics, risk metrics, existing `daily_metrics` fields, and daily prices into `team_risk`.

## Important limits / team decisions

- The SQL file `02_create_new_tables.sql` is a draft schema and includes `scores`; confirm the final columns with the scoring owner before applying it to a shared database.
- The loader does **not** populate `security` / FIGI. That requires the team's OpenFIGI source/API access and its chosen identifier mapping; no API key or FIGI source file was among the supplied files.
- The loader records the current local date as `as_of_date` for the downloaded Yahoo snapshot. Run all snapshot loaders on the same day for consistent joins.
- `daily_metrics` uses the existing base schema's `date` column; the two new metric tables use `as_of_date`.
- The scorer expects a joined input with `sector`, `beta`, `volatility_1y`, `debt_to_equity`, `dividend_yield`, `payout_ratio`, `free_cashflow`, and `fcf_dividend_coverage`. Those fields are split across `company`, `daily_metrics`, `dividend_metrics`, and `risk_metrics`; the scoring owner should query/join them before calling `build_prototype_scores`.
- No live Yahoo downloads or writes to the team's MySQL instance have been performed from this package. Generated CSVs and DB load counts must come from running the commands in your team's environment.

## Setup (Windows PowerShell)

From the extracted `data_submission` folder:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install yfinance pandas numpy requests lxml mysql-connector-python
```

## Run order

### 1. Generate coverage evidence (full S&P 500)

```powershell
python scripts\coverage_check.py --pause 2 --outdir data
```

This creates `data\coverage_report.csv` and `data\coverage_summary.csv`. If Yahoo rate-limits requests, rerun with `--pause 3` or `--pause 4`. A partial run is not a full-universe report; check the requested/OK counts and error column.

### 2. Build one-year fundamentals and risk metrics

```powershell
python scripts\build_pilot_dataset.py --pause 2 --outdir data
```

For a quick test first, use `--limit 10`. For a full run, omit `--limit`. If interrupted, use `--resume`.

### 3. Export one-year daily prices

```powershell
python scripts\export_daily_prices.py --pause 2 --out data\daily_prices.csv
```

For a quick test, add `--limit 10`. If interrupted, rerun with `--resume`.

### 4. Create tables and load the database

Run these from a MySQL client connected to the project database, in order:

```sql
CREATE DATABASE IF NOT EXISTS team_risk;
USE team_risk;
SOURCE sql/01_create_tables.sql;
SOURCE sql/02_create_new_tables.sql;
```

Set database credentials in PowerShell (do not put passwords in source code):

```powershell
$env:DB_HOST="YOUR_MYSQL_HOST"
$env:DB_PORT="3306"
$env:DB_NAME="team_risk"
$env:DB_USER="YOUR_DB_USER"
$env:DB_PASSWORD="YOUR_DB_PASSWORD"
python scripts\mysql_load.py --metrics data\pilot_metrics.csv --prices data\daily_prices.csv
```

To load metrics without daily prices, add `--skip-prices`.

## What to submit / hand off

- `sql/02_create_new_tables.sql` (after scoring-owner approval)
- `data/coverage_report.csv` and `data/coverage_summary.csv`
- `data/pilot_metrics.csv`
- `data/daily_prices.csv`
- `scripts/mysql_load.py`, plus a short note with the actual MySQL load output/counts
- This README, including any rate-limit failures and unresolved FIGI/security loading

## Data conventions

- Ratio/yield fractions: `0.05` means 5%.
- Yahoo `dividendYield` and `fiveYearAvgDividendYield`: divided by 100 by the provided pilot builder.
- Yahoo `debtToEquity`: divided by 100 by the provided pilot builder.
- `payoutRatio`: kept as Yahoo's fraction.
- `exDividendDate`: Unix seconds converted to UTC calendar date.
- Missing or non-finite numeric values: left blank in CSV and inserted as SQL `NULL`, not zero.
- `volatility_1y`: standard deviation of daily close-to-close returns multiplied by sqrt(252), using last 252 trading rows; builder requires at least 200 price days by default.
- `max_drawdown_1y`: minimum close-price drawdown from the running peak over the same period.
