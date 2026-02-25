# Whale Tracker

ETL pipeline and daily signal report for tracking insider trading (SEC Form 3/4/5), institutional holdings (SEC Form 13F), beneficial ownership changes (13D/13G), and daily market signals (FINRA block trades, short interest).

Data is normalised into SQLite and analysed by a scoring engine that produces a ranked daily digest of tickers showing signs of unusual smart-money accumulation.

## Quick Start

```bash
# Create virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

# Install (editable, with dev/test dependencies)
pip install -e ".[dev]"

# Copy and edit environment config
copy .env.example .env        # Windows
# cp .env.example .env        # Linux/macOS

# IMPORTANT: edit .env and set SEC_USER_AGENT to your email (SEC requires it)

# Initialize database
python -m whale_tracker.cli init-db

# Run quarterly backfill (single quarter)
python -m whale_tracker.cli quarterly --source 345 --quarter 2025-Q4

# Run quarterly backfill (range)
python -m whale_tracker.cli quarterly --source all --quarters 2024-Q1 2025-Q4

# Run daily update (yesterday by default)
python -m whale_tracker.cli daily

# Run daily update for a specific date
python -m whale_tracker.cli daily --date 2025-02-24

# Run only EDGAR daily (skip FINRA)
python -m whale_tracker.cli daily --date 2025-02-24 --sources edgar

# Generate daily bull signal report (console table, defaults to yesterday)
python -m whale_tracker.cli report

# Report for a specific date with 14-day lookback, top 30, save as JSON
python -m whale_tracker.cli report --date 2025-02-24 --lookback 14 --top 30 --output json

# Run tests
pytest tests/ -v
```

## Data Sources

### Quarterly (backfill / full history)

| Source | Content | Frequency | Reference |
|--------|---------|-----------|-----------|
| SEC Form 345 bulk | Insider transactions (Form 3/4/5) | Quarterly ZIP | [SEC DERA](https://www.sec.gov/about/dera_form-345) |
| SEC Form 13F bulk | Institutional holdings | Quarterly ZIP | [SEC 13F](https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets) |

### Daily (stay on time with moves)

| Source | Content | Frequency | Reference |
|--------|---------|-----------|-----------|
| EDGAR daily index | Form 4 (insider trades), 13D/13G (5%+ stakes) | Daily | [EDGAR daily-index](https://www.sec.gov/Archives/edgar/daily-index/) |
| FINRA short sale volume | Short sale volume by symbol (RegSHO) | Daily | [FINRA](https://www.finra.org/) |
| FINRA block summary | Block/large trades (OTC transparency) | Daily | [FINRA Developer](https://developer.finra.org/) |

## Configuration

Copy `.env.example` to `.env` and set:

| Variable | Required | Description |
|----------|----------|-------------|
| `DB_PATH` | No | SQLite file path (default: `data/whale_tracker.db`) |
| `CACHE_DIR` | No | Downloaded files cache (default: `data/cache`) |
| `SEC_USER_AGENT` | **Yes** | SEC requires a descriptive User-Agent with contact email |
| `SEC_REQUEST_DELAY` | No | Seconds between SEC requests (default: 0.2 = 5 req/s) |
| `FINRA_API_KEY` | No | FINRA API key if required after registration |
| `LOG_LEVEL` | No | Python logging level (default: INFO) |

## Database Schema

All tables are defined in `schema.sql`.  Run `init-db` to create them.

### Insider Transactions (Form 3/4/5)

- `insider_submissions` -- one row per filing (accession number, issuer, form type, dates)
- `insider_reporting_owners` -- reporting persons per filing (CIK, name, roles)
- `insider_nonderiv_transactions` -- stock purchases/sales (code, shares, price, A/D)
- `insider_nonderiv_holdings` -- non-derivative holdings reported
- `insider_deriv_transactions` -- derivative/option transactions
- `insider_deriv_holdings` -- derivative holdings

### Institutional Holdings (Form 13F)

- `institutional_filings` -- one row per 13F filing (manager, period, totals)
- `institutional_holdings` -- per-security positions (CUSIP, shares, value, discretion)

### Beneficial Ownership (Form 13D/13G)

- `beneficial_ownership_filings` -- 5%+ ownership filings (filer, issuer, percent, shares)

### FINRA Daily Data

- `finra_short_interest` -- daily short sale volume per symbol
- `finra_block_summary` -- daily block trade summary per symbol

### ETL Bookkeeping

- `etl_runs` -- log of each ETL run (mode, source, status, row counts)

## Architecture

```
CLI (cli.py)
 |
 |-- quarterly mode
 |    |-- extract/sec_345.py      --> download SEC Form 345 ZIPs
 |    |-- extract/sec_13f.py      --> download SEC Form 13F ZIPs
 |    |-- transform/sec_345.py    --> parse TSV flat files
 |    |-- transform/sec_13f.py    --> parse TSV flat files
 |    +-- load/writer.py          --> idempotent upsert to SQLite
 |
 |-- daily mode
 |    |-- extract/edgar_daily.py  --> fetch EDGAR daily index, filter form types
 |    |-- transform/edgar_filing_parser.py --> parse Form 4 XML, 13D/13G SGML
 |    |-- extract/finra.py        --> fetch FINRA short volume + block summary
 |    |-- transform/finra.py      --> validate FINRA data
 |    +-- load/writer.py          --> idempotent upsert to SQLite
 |
 |-- report mode
 |    |-- analyze/signals.py      --> 5 SQL signal queries against SQLite
 |    |-- analyze/scorer.py       --> per-ticker weighted bull_score (0–100)
 |    +-- analyze/formatter.py    --> console table + JSON file output
 |
 +-- extract/base.py              --> shared HTTP: rate limiting, retries, caching
```

## Daily Bull Signal Report

The `report` command scores every ticker that appeared in any signal and prints a ranked table:

```
==============================================================
  Whale Tracker — Bull Signal Report  2025-02-24
==============================================================

Rank  Ticker    Score    Insider $  Insiders  Stake   Block   Short Δ  Company
─────────────────────────────────────────────────────────────────────────────────
   1  ACME       73.5      $2.1M         3     13D      4.2x    -12.0%  Acme Corp
   2  XYZ        58.0      $800K         1      —       2.8x     -5.3%  Xyz Inc
   3  FOO        41.0        —           0     13G        —      -8.1%  Foo Holdings
  ...
```

### Signals and weights

| Signal | Weight | Source table | Description |
|---|---|---|---|
| Insider open-market buys | 35 | `insider_nonderiv_transactions` | Log-scaled total notional of `P` (open-market purchase) transactions filed in the lookback window |
| Cluster insider buying | 25 | same | 2+ distinct insiders buying the same ticker on the same day — indicates coordinated conviction |
| New large stake (SC 13D/13G) | 20 | `beneficial_ownership_filings` | Activist 13D scores full weight; passive 13G scores half weight |
| Block trade surge | 12 | `finra_block_summary` | Today's block notional vs 20-day trailing average — unusual institutional accumulation |
| Short ratio drop | 8 | `finra_short_interest` | Day-over-day drop in short_volume / total_volume — easing shorting pressure |

### Recommended daily workflow

```bash
# 1. Ingest yesterday's data
python -m whale_tracker.cli daily

# 2. Generate and review the report
python -m whale_tracker.cli report

# 3. Optionally save as JSON for downstream use
python -m whale_tracker.cli report --output json
# → data/reports/YYYY-MM-DD.json
```

## Runbook

### Quarterly backfill

Re-running with the same quarter is idempotent (INSERT OR REPLACE by primary key).
New quarters: check [SEC DERA 345](https://www.sec.gov/about/dera_form-345) and [SEC 13F](https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets) for new ZIPs.

### Daily updates and report

Run once per business day, ideally after market close (e.g. 7 PM ET via cron/Task Scheduler):

```bash
python -m whale_tracker.cli daily
python -m whale_tracker.cli report
```

The EDGAR daily index for a given date is available after all filings for that day are processed.
If a filing fetch fails (timeout, 429), it is logged and skipped; the rest of the day continues.
Re-running the same date is idempotent.

The `report` command reads only from the local database — it makes no network requests and can be re-run as many times as needed with different `--lookback` or `--top` values.

### Rate limits

- **SEC EDGAR:** Max 10 requests/second. Default `SEC_REQUEST_DELAY=0.2` gives ~5 req/s.
- **FINRA:** Check [developer.finra.org](https://developer.finra.org/) for current limits.

### External documentation

Column definitions for parsers come from:
- [Insider Transactions readme (PDF)](https://www.sec.gov/files/insider_transactions_readme.pdf)
- [Form 13F readme (PDF)](https://www.sec.gov/files/form_13f_readme.pdf)
- [EDGAR Ownership XML Technical Specification v2](https://www.sec.gov/info/edgar/ownershipxmltechspec-v2.htm)
