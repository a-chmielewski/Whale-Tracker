-- Whale Tracker — Database Schema
-- Storage for SEC insider/institutional filings and FINRA market data.
-- Designed for SQLite; uses standard SQL so it can migrate to PostgreSQL.

-- =========================================================================
-- INSIDER TRANSACTIONS  (SEC Form 3/4/5  — quarterly bulk + daily EDGAR)
-- =========================================================================

CREATE TABLE IF NOT EXISTS insider_submissions (
    accession_number  TEXT    NOT NULL,
    filing_date       TEXT    NOT NULL,
    form_type         TEXT    NOT NULL,          -- '3', '4', '5', '3/A', '4/A', '5/A'
    issuer_cik        TEXT    NOT NULL,
    issuer_name       TEXT,
    issuer_ticker     TEXT,
    -- Ownership document metadata
    period_of_report  TEXT,
    date_of_original  TEXT,
    no_securities_owned INTEGER DEFAULT 0,
    not_subject_to_section_16 INTEGER DEFAULT 0,
    -- Provenance
    ingest_source     TEXT    NOT NULL DEFAULT 'BULK_345', -- 'BULK_345' or 'EDGAR_DAILY'
    region            TEXT    NOT NULL DEFAULT 'US',
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (accession_number)
);

CREATE TABLE IF NOT EXISTS insider_reporting_owners (
    accession_number  TEXT    NOT NULL,
    owner_cik         TEXT    NOT NULL,
    owner_name        TEXT,
    is_director       INTEGER DEFAULT 0,
    is_officer        INTEGER DEFAULT 0,
    is_ten_pct_owner  INTEGER DEFAULT 0,
    is_other          INTEGER DEFAULT 0,
    officer_title     TEXT,
    -- Owner address (optional)
    street1           TEXT,
    street2           TEXT,
    city              TEXT,
    state             TEXT,
    zip_code          TEXT,
    PRIMARY KEY (accession_number, owner_cik),
    FOREIGN KEY (accession_number) REFERENCES insider_submissions(accession_number)
);

CREATE TABLE IF NOT EXISTS insider_nonderiv_transactions (
    accession_number       TEXT    NOT NULL,
    transaction_idx        INTEGER NOT NULL,     -- sequence within the filing
    security_title         TEXT,
    transaction_date       TEXT,
    deemed_execution_date  TEXT,
    transaction_code       TEXT,                  -- P, S, A, M, etc.
    equity_swap_involved   INTEGER DEFAULT 0,
    transaction_shares     REAL,
    transaction_price      REAL,
    transaction_acquired_disposed TEXT,           -- 'A' or 'D'
    shares_owned_after     REAL,
    direct_or_indirect     TEXT,                  -- 'D' or 'I'
    nature_of_ownership    TEXT,
    PRIMARY KEY (accession_number, transaction_idx),
    FOREIGN KEY (accession_number) REFERENCES insider_submissions(accession_number)
);

CREATE TABLE IF NOT EXISTS insider_nonderiv_holdings (
    accession_number       TEXT    NOT NULL,
    holding_idx            INTEGER NOT NULL,
    security_title         TEXT,
    shares_owned           REAL,
    direct_or_indirect     TEXT,
    nature_of_ownership    TEXT,
    PRIMARY KEY (accession_number, holding_idx),
    FOREIGN KEY (accession_number) REFERENCES insider_submissions(accession_number)
);

CREATE TABLE IF NOT EXISTS insider_deriv_transactions (
    accession_number       TEXT    NOT NULL,
    transaction_idx        INTEGER NOT NULL,
    security_title         TEXT,
    conversion_or_exercise_price REAL,
    transaction_date       TEXT,
    deemed_execution_date  TEXT,
    transaction_code       TEXT,
    equity_swap_involved   INTEGER DEFAULT 0,
    transaction_shares     REAL,
    transaction_price      REAL,
    transaction_acquired_disposed TEXT,
    exercise_date          TEXT,
    expiration_date        TEXT,
    underlying_security_title TEXT,
    underlying_security_shares REAL,
    shares_owned_after     REAL,
    direct_or_indirect     TEXT,
    nature_of_ownership    TEXT,
    PRIMARY KEY (accession_number, transaction_idx),
    FOREIGN KEY (accession_number) REFERENCES insider_submissions(accession_number)
);

CREATE TABLE IF NOT EXISTS insider_deriv_holdings (
    accession_number       TEXT    NOT NULL,
    holding_idx            INTEGER NOT NULL,
    security_title         TEXT,
    conversion_or_exercise_price REAL,
    exercise_date          TEXT,
    expiration_date        TEXT,
    underlying_security_title TEXT,
    underlying_security_shares REAL,
    shares_owned           REAL,
    direct_or_indirect     TEXT,
    nature_of_ownership    TEXT,
    PRIMARY KEY (accession_number, holding_idx),
    FOREIGN KEY (accession_number) REFERENCES insider_submissions(accession_number)
);

-- =========================================================================
-- INSTITUTIONAL HOLDINGS  (SEC Form 13F  — quarterly bulk)
-- =========================================================================

CREATE TABLE IF NOT EXISTS institutional_filings (
    accession_number  TEXT    NOT NULL,
    filing_date       TEXT    NOT NULL,
    form_type         TEXT    NOT NULL,          -- '13F-HR', '13F-HR/A', '13F-NT', etc.
    manager_cik       TEXT    NOT NULL,
    manager_name      TEXT,
    period_of_report  TEXT,                      -- quarter-end date
    report_type       TEXT,
    other_managers_count INTEGER DEFAULT 0,
    table_entry_total INTEGER DEFAULT 0,
    table_value_total REAL    DEFAULT 0,
    ingest_source     TEXT    NOT NULL DEFAULT 'BULK_13F',
    region            TEXT    NOT NULL DEFAULT 'US',
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (accession_number)
);

CREATE TABLE IF NOT EXISTS institutional_holdings (
    accession_number  TEXT    NOT NULL,
    holding_idx       INTEGER NOT NULL,
    issuer_name       TEXT,
    title_of_class    TEXT,
    cusip             TEXT,
    figi              TEXT,
    value_x1000       REAL,                      -- value in thousands of USD
    shares_or_principal REAL,
    shares_or_principal_type TEXT,                -- 'SH' or 'PRN'
    put_call          TEXT,                       -- 'PUT', 'CALL', or NULL
    investment_discretion TEXT,                   -- 'SOLE', 'DEFINED', 'OTHER'
    voting_authority_sole   INTEGER DEFAULT 0,
    voting_authority_shared INTEGER DEFAULT 0,
    voting_authority_none   INTEGER DEFAULT 0,
    other_manager     TEXT,
    PRIMARY KEY (accession_number, holding_idx),
    FOREIGN KEY (accession_number) REFERENCES institutional_filings(accession_number)
);

-- =========================================================================
-- BENEFICIAL OWNERSHIP  (SEC Form 13D / 13G  — daily EDGAR)
-- =========================================================================

CREATE TABLE IF NOT EXISTS beneficial_ownership_filings (
    accession_number  TEXT    NOT NULL,
    filing_date       TEXT    NOT NULL,
    form_type         TEXT    NOT NULL,          -- 'SC 13D', 'SC 13D/A', 'SC 13G', etc.
    filer_cik         TEXT    NOT NULL,
    filer_name        TEXT,
    issuer_cik        TEXT,
    issuer_name       TEXT,
    issuer_ticker     TEXT,
    date_of_event     TEXT,
    -- Aggregate holding reported (if parseable)
    shares_beneficially_owned REAL,
    percent_of_class  REAL,
    ingest_source     TEXT    NOT NULL DEFAULT 'EDGAR_DAILY',
    region            TEXT    NOT NULL DEFAULT 'US',
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (accession_number)
);

-- =========================================================================
-- FINRA — Block Trade Summary (daily)
-- =========================================================================

CREATE TABLE IF NOT EXISTS finra_block_summary (
    trade_date        TEXT    NOT NULL,
    symbol            TEXT    NOT NULL,
    total_trades      INTEGER,
    total_shares      REAL,
    total_notional    REAL,
    ingest_source     TEXT    NOT NULL DEFAULT 'FINRA',
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (trade_date, symbol)
);

-- =========================================================================
-- FINRA — Short Interest / Short Sale Volume (daily)
-- =========================================================================

CREATE TABLE IF NOT EXISTS finra_short_interest (
    report_date       TEXT    NOT NULL,
    symbol            TEXT    NOT NULL,
    short_volume      REAL,
    short_exempt_volume REAL,
    total_volume      REAL,
    ingest_source     TEXT    NOT NULL DEFAULT 'FINRA',
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (report_date, symbol)
);

-- =========================================================================
-- ETL bookkeeping — track what has been loaded
-- =========================================================================

CREATE TABLE IF NOT EXISTS etl_runs (
    run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    mode              TEXT    NOT NULL,          -- 'quarterly' or 'daily'
    source            TEXT    NOT NULL,          -- '345', '13f', 'edgar_daily', 'finra'
    parameter         TEXT    NOT NULL,          -- quarter label or date
    status            TEXT    NOT NULL DEFAULT 'started',  -- started, completed, failed
    rows_loaded       INTEGER DEFAULT 0,
    started_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    finished_at       TEXT
);

-- =========================================================================
-- Indexes for common query patterns
-- =========================================================================

CREATE INDEX IF NOT EXISTS idx_insider_sub_issuer ON insider_submissions(issuer_cik);
CREATE INDEX IF NOT EXISTS idx_insider_sub_filing_date ON insider_submissions(filing_date);
CREATE INDEX IF NOT EXISTS idx_insider_trans_date ON insider_nonderiv_transactions(transaction_date);
CREATE INDEX IF NOT EXISTS idx_insider_trans_code ON insider_nonderiv_transactions(transaction_code);

CREATE INDEX IF NOT EXISTS idx_inst_filings_manager ON institutional_filings(manager_cik);
CREATE INDEX IF NOT EXISTS idx_inst_filings_period ON institutional_filings(period_of_report);
CREATE INDEX IF NOT EXISTS idx_inst_holdings_cusip ON institutional_holdings(cusip);

CREATE INDEX IF NOT EXISTS idx_bo_filings_issuer ON beneficial_ownership_filings(issuer_cik);
CREATE INDEX IF NOT EXISTS idx_bo_filings_date ON beneficial_ownership_filings(filing_date);

CREATE INDEX IF NOT EXISTS idx_finra_block_date ON finra_block_summary(trade_date);
CREATE INDEX IF NOT EXISTS idx_finra_short_date ON finra_short_interest(report_date);
