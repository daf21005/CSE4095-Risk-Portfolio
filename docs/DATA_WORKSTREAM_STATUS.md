> **Note (added when merged into the repo):** this file was written by a teammate when handing off
> the data code, before it was run. Several items below were later run; see `RUN_LOG.md`.
> What was actually run, with real counts, is in `RUN_LOG.md`.

# Data workstream handoff status

## Prepared in this package
- Full-S&P-500-capable coverage checker (the originally uploaded checker only had a fixed sample).
- One-year daily OHLCV + adjusted-close export, including a resume option.
- Existing pilot fundamental/risk builder retained, with company name added to its CSV output.
- MySQL upsert loader for company/sector, dividend_metrics, risk_metrics, daily_metrics, and daily_price.
- Schema files, unit/missing-value conventions, run instructions, and smoke-tested scorer/price-metric functions.
- Fixed a pandas mixed-row dtype issue in the supplied prototype scorer so its weighted-composite calculation runs in the current environment.

## Not yet completed (requires the team's environment or approval)
- Live Yahoo Finance CSV generation: this environment did not execute the full S&P 500 downloads.
- MySQL schema application and data insertion: requires your team's database host, credentials, network access, and permission.
- `security` / FIGI population: requires the team's OpenFIGI credentials/source and mapping agreement.
- Approval of the draft `02_create_new_tables.sql` columns with the scoring owner.

Do not report these as completed until you run them and record the actual output counts.
