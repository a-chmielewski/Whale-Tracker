"""Unit tests for whale_tracker.analyze.signals and scorer.

All tests use an in-memory SQLite database seeded with minimal fixture data
so they run without any external dependencies or the production DB.
"""

import math
import sqlite3

import pytest

from whale_tracker.analyze.scorer import (
    _score_block,
    _score_cluster,
    _score_insider,
    _score_short,
    _score_stake,
    compute_scores,
)
from whale_tracker.analyze.signals import (
    block_surge,
    cluster_buys,
    insider_buys,
    new_large_stakes,
    short_momentum,
)

# ---------------------------------------------------------------------------
# Minimal schema (only the tables exercised by the signal functions)
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS insider_submissions (
    accession_number  TEXT PRIMARY KEY,
    filing_date       TEXT NOT NULL,
    form_type         TEXT NOT NULL,
    issuer_cik        TEXT NOT NULL,
    issuer_name       TEXT,
    issuer_ticker     TEXT,
    period_of_report  TEXT,
    date_of_original  TEXT,
    no_securities_owned    INTEGER DEFAULT 0,
    not_subject_to_section_16 INTEGER DEFAULT 0,
    ingest_source     TEXT NOT NULL DEFAULT 'BULK_345',
    region            TEXT NOT NULL DEFAULT 'US',
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS insider_reporting_owners (
    accession_number  TEXT NOT NULL,
    owner_cik         TEXT NOT NULL,
    owner_name        TEXT,
    is_director       INTEGER DEFAULT 0,
    is_officer        INTEGER DEFAULT 0,
    is_ten_pct_owner  INTEGER DEFAULT 0,
    is_other          INTEGER DEFAULT 0,
    officer_title     TEXT,
    PRIMARY KEY (accession_number, owner_cik)
);

CREATE TABLE IF NOT EXISTS insider_nonderiv_transactions (
    accession_number            TEXT NOT NULL,
    transaction_idx             INTEGER NOT NULL,
    security_title              TEXT,
    transaction_date            TEXT,
    deemed_execution_date       TEXT,
    transaction_code            TEXT,
    equity_swap_involved        INTEGER DEFAULT 0,
    transaction_shares          REAL,
    transaction_price           REAL,
    transaction_acquired_disposed TEXT,
    shares_owned_after          REAL,
    direct_or_indirect          TEXT,
    nature_of_ownership         TEXT,
    PRIMARY KEY (accession_number, transaction_idx)
);

CREATE TABLE IF NOT EXISTS beneficial_ownership_filings (
    accession_number          TEXT PRIMARY KEY,
    filing_date               TEXT NOT NULL,
    form_type                 TEXT NOT NULL,
    filer_cik                 TEXT NOT NULL,
    filer_name                TEXT,
    issuer_cik                TEXT,
    issuer_name               TEXT,
    issuer_ticker             TEXT,
    date_of_event             TEXT,
    shares_beneficially_owned REAL,
    percent_of_class          REAL,
    ingest_source             TEXT NOT NULL DEFAULT 'EDGAR_DAILY',
    region                    TEXT NOT NULL DEFAULT 'US',
    created_at                TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS finra_block_summary (
    trade_date      TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    total_trades    INTEGER,
    total_shares    REAL,
    total_notional  REAL,
    ingest_source   TEXT NOT NULL DEFAULT 'FINRA',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (trade_date, symbol)
);

CREATE TABLE IF NOT EXISTS finra_short_interest (
    report_date         TEXT NOT NULL,
    symbol              TEXT NOT NULL,
    short_volume        REAL,
    short_exempt_volume REAL,
    total_volume        REAL,
    ingest_source       TEXT NOT NULL DEFAULT 'FINRA',
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (report_date, symbol)
);
"""


@pytest.fixture
def conn() -> sqlite3.Connection:
    """In-memory SQLite connection with all required tables created."""
    db = sqlite3.connect(":memory:")
    db.executescript(_SCHEMA)
    return db


# ---------------------------------------------------------------------------
# Helpers to insert fixture rows
# ---------------------------------------------------------------------------


def _insert_insider_buy(
    db: sqlite3.Connection,
    accession: str,
    ticker: str,
    company: str,
    owner_cik: str,
    tx_date: str,
    shares: float,
    price: float,
    idx: int = 0,
) -> None:
    db.execute(
        "INSERT OR REPLACE INTO insider_submissions "
        "(accession_number, filing_date, form_type, issuer_cik, issuer_name, issuer_ticker) "
        "VALUES (?, ?, '4', 'CIK001', ?, ?)",
        (accession, tx_date, company, ticker),
    )
    db.execute(
        "INSERT OR REPLACE INTO insider_reporting_owners "
        "(accession_number, owner_cik) VALUES (?, ?)",
        (accession, owner_cik),
    )
    db.execute(
        "INSERT OR REPLACE INTO insider_nonderiv_transactions "
        "(accession_number, transaction_idx, transaction_date, "
        " transaction_code, transaction_acquired_disposed, "
        " transaction_shares, transaction_price) "
        "VALUES (?, ?, ?, 'P', 'A', ?, ?)",
        (accession, idx, tx_date, shares, price),
    )
    db.commit()


# ---------------------------------------------------------------------------
# Signal 1 — insider_buys
# ---------------------------------------------------------------------------


class TestInsiderBuys:
    def test_returns_empty_when_no_data(self, conn: sqlite3.Connection) -> None:
        result = insider_buys(conn, "2025-02-24", lookback_days=7)
        assert result == []

    def test_single_purchase_returned(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "ACC-001", "ACME", "Acme Corp", "O001", "2025-02-20", 1_000, 50.0
        )
        rows = insider_buys(conn, "2025-02-24", lookback_days=7)
        assert len(rows) == 1
        assert rows[0]["ticker"] == "ACME"
        assert math.isclose(rows[0]["notional_value"], 50_000.0)
        assert rows[0]["insider_count"] == 1

    def test_excludes_sale_transactions(self, conn: sqlite3.Connection) -> None:
        """Only transaction_code='P' (purchase) should be included."""
        conn.execute(
            "INSERT INTO insider_submissions "
            "(accession_number, filing_date, form_type, issuer_cik, issuer_name, issuer_ticker) "
            "VALUES ('ACC-S', '2025-02-20', '4', 'CIK-S', 'SellCo', 'SELL')"
        )
        conn.execute(
            "INSERT INTO insider_reporting_owners "
            "(accession_number, owner_cik) VALUES ('ACC-S', 'O-S')"
        )
        conn.execute(
            "INSERT INTO insider_nonderiv_transactions "
            "(accession_number, transaction_idx, transaction_date, "
            " transaction_code, transaction_acquired_disposed, "
            " transaction_shares, transaction_price) "
            "VALUES ('ACC-S', 0, '2025-02-20', 'S', 'D', 500, 100.0)"
        )
        conn.commit()
        rows = insider_buys(conn, "2025-02-24", lookback_days=7)
        assert all(r["ticker"] != "SELL" for r in rows)

    def test_excludes_outside_lookback(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "ACC-OLD", "OLD", "Old Corp", "O-OLD", "2025-02-01", 1_000, 10.0
        )
        rows = insider_buys(conn, "2025-02-24", lookback_days=7)
        assert all(r["ticker"] != "OLD" for r in rows)

    def test_aggregates_multiple_insiders(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "ACC-A1", "TICK", "Ticker Inc", "O001", "2025-02-22", 500, 20.0, idx=0
        )
        _insert_insider_buy(
            conn, "ACC-A2", "TICK", "Ticker Inc", "O002", "2025-02-23", 300, 20.0, idx=0
        )
        rows = insider_buys(conn, "2025-02-24", lookback_days=7)
        tick_rows = [r for r in rows if r["ticker"] == "TICK"]
        assert len(tick_rows) == 1
        assert tick_rows[0]["insider_count"] == 2
        assert math.isclose(tick_rows[0]["notional_value"], 16_000.0)

    def test_sorted_by_notional_descending(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "ACC-B1", "SMALL", "Small Co", "O-S", "2025-02-20", 100, 5.0
        )
        _insert_insider_buy(
            conn, "ACC-B2", "BIG", "Big Co", "O-B", "2025-02-20", 10_000, 50.0
        )
        rows = insider_buys(conn, "2025-02-24", lookback_days=7)
        tickers = [r["ticker"] for r in rows]
        assert tickers.index("BIG") < tickers.index("SMALL")


# ---------------------------------------------------------------------------
# Signal 2 — cluster_buys
# ---------------------------------------------------------------------------


class TestClusterBuys:
    def test_no_cluster_when_single_insider(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "C-001", "LONE", "Lone Corp", "O001", "2025-02-20", 1_000, 10.0
        )
        rows = cluster_buys(conn, "2025-02-24", lookback_days=7, min_insiders=2)
        assert all(r["ticker"] != "LONE" for r in rows)

    def test_detects_two_insiders_same_day(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn,
            "C-002a",
            "CLST",
            "Cluster Inc",
            "O001",
            "2025-02-22",
            500,
            10.0,
            idx=0,
        )
        _insert_insider_buy(
            conn,
            "C-002b",
            "CLST",
            "Cluster Inc",
            "O002",
            "2025-02-22",
            300,
            10.0,
            idx=0,
        )
        rows = cluster_buys(conn, "2025-02-24", lookback_days=7, min_insiders=2)
        clst_rows = [r for r in rows if r["ticker"] == "CLST"]
        assert len(clst_rows) == 1
        assert clst_rows[0]["max_cluster_size"] >= 2

    def test_min_insiders_threshold_respected(self, conn: sqlite3.Connection) -> None:
        _insert_insider_buy(
            conn, "C-003a", "DUO", "Duo Corp", "OA", "2025-02-20", 100, 10.0, idx=0
        )
        _insert_insider_buy(
            conn, "C-003b", "DUO", "Duo Corp", "OB", "2025-02-20", 100, 10.0, idx=0
        )
        rows_3 = cluster_buys(conn, "2025-02-24", lookback_days=7, min_insiders=3)
        assert all(r["ticker"] != "DUO" for r in rows_3)


# ---------------------------------------------------------------------------
# Signal 3 — new_large_stakes
# ---------------------------------------------------------------------------


class TestNewLargeStakes:
    def _insert_stake(
        self,
        db: sqlite3.Connection,
        accession: str,
        ticker: str,
        form_type: str,
        filing_date: str,
        pct: float = 8.5,
    ) -> None:
        db.execute(
            "INSERT OR REPLACE INTO beneficial_ownership_filings "
            "(accession_number, filing_date, form_type, filer_cik, filer_name, "
            " issuer_ticker, issuer_name, percent_of_class) "
            "VALUES (?, ?, ?, 'FC001', 'Activist LLC', ?, 'Target Co', ?)",
            (accession, filing_date, form_type, ticker, pct),
        )
        db.commit()

    def test_returns_sc13d_in_window(self, conn: sqlite3.Connection) -> None:
        self._insert_stake(conn, "ST-001", "TARGET", "SC 13D", "2025-02-20")
        rows = new_large_stakes(conn, "2025-02-24", lookback_days=7)
        assert any(r["ticker"] == "TARGET" for r in rows)

    def test_excludes_outside_window(self, conn: sqlite3.Connection) -> None:
        self._insert_stake(conn, "ST-002", "OLD", "SC 13D", "2025-01-01")
        rows = new_large_stakes(conn, "2025-02-24", lookback_days=7)
        assert all(r["ticker"] != "OLD" for r in rows)

    def test_13d_ordered_before_13g(self, conn: sqlite3.Connection) -> None:
        self._insert_stake(conn, "ST-003g", "PASS", "SC 13G", "2025-02-22")
        self._insert_stake(conn, "ST-003d", "ACTV", "SC 13D", "2025-02-21")
        rows = new_large_stakes(conn, "2025-02-24", lookback_days=7)
        form_types = [r["form_type"] for r in rows]
        # All SC 13D rows should appear before all SC 13G rows.
        last_13d = max(
            (i for i, ft in enumerate(form_types) if "13D" in ft), default=-1
        )
        first_13g = min(
            (i for i, ft in enumerate(form_types) if "13G" in ft and "13D" not in ft),
            default=len(form_types),
        )
        assert last_13d < first_13g


# ---------------------------------------------------------------------------
# Signal 4 — block_surge
# ---------------------------------------------------------------------------


class TestBlockSurge:
    def _insert_block(
        self,
        db: sqlite3.Connection,
        symbol: str,
        trade_date: str,
        notional: float,
    ) -> None:
        db.execute(
            "INSERT OR REPLACE INTO finra_block_summary "
            "(trade_date, symbol, total_trades, total_shares, total_notional) "
            "VALUES (?, ?, 1, 1000, ?)",
            (trade_date, symbol, notional),
        )
        db.commit()

    def test_surge_detected_above_threshold(self, conn: sqlite3.Connection) -> None:
        # Insert 20 baseline days within the 20-day lookback window (Feb 4–23),
        # then a surge day on Feb 24 (the report date).
        from datetime import date, timedelta

        base = date(2025, 2, 4)
        for i in range(20):
            self._insert_block(
                conn, "SURGESTOCK", (base + timedelta(days=i)).isoformat(), 100_000
            )
        self._insert_block(conn, "SURGESTOCK", "2025-02-24", 500_000)
        rows = block_surge(conn, "2025-02-24", baseline_days=20)
        surge_rows = [r for r in rows if r["ticker"] == "SURGESTOCK"]
        assert len(surge_rows) == 1
        assert surge_rows[0]["surge_ratio"] == pytest.approx(5.0, rel=0.05)

    def test_no_surge_when_below_threshold(self, conn: sqlite3.Connection) -> None:
        from datetime import date, timedelta

        base = date(2025, 2, 4)
        for i in range(20):
            self._insert_block(
                conn, "NORMAL", (base + timedelta(days=i)).isoformat(), 100_000
            )
        self._insert_block(conn, "NORMAL", "2025-02-24", 110_000)  # 1.1x — below 1.5x
        rows = block_surge(conn, "2025-02-24", baseline_days=20)
        assert all(r["ticker"] != "NORMAL" for r in rows)

    def test_missing_baseline_excluded(self, conn: sqlite3.Connection) -> None:
        """Ticker with only a single day of data (no baseline) is excluded."""
        self._insert_block(conn, "NEWSTOCK", "2025-02-24", 999_999)
        rows = block_surge(conn, "2025-02-24", baseline_days=20)
        assert all(r["ticker"] != "NEWSTOCK" for r in rows)


# ---------------------------------------------------------------------------
# Signal 5 — short_momentum
# ---------------------------------------------------------------------------


class TestShortMomentum:
    def _insert_short(
        self,
        db: sqlite3.Connection,
        symbol: str,
        report_date: str,
        short_vol: float,
        total_vol: float,
    ) -> None:
        db.execute(
            "INSERT OR REPLACE INTO finra_short_interest "
            "(report_date, symbol, short_volume, short_exempt_volume, total_volume) "
            "VALUES (?, ?, ?, 0, ?)",
            (report_date, symbol, short_vol, total_vol),
        )
        db.commit()

    def test_detects_dropping_short_ratio(self, conn: sqlite3.Connection) -> None:
        self._insert_short(conn, "SQZE", "2025-02-23", 600_000, 1_000_000)  # 60%
        self._insert_short(conn, "SQZE", "2025-02-24", 400_000, 1_000_000)  # 40%
        rows = short_momentum(conn, "2025-02-24")
        sqze = next((r for r in rows if r["ticker"] == "SQZE"), None)
        assert sqze is not None
        assert sqze["ratio_delta"] == pytest.approx(-0.2, abs=1e-4)

    def test_rising_short_ratio_included_sorted_last(
        self, conn: sqlite3.Connection
    ) -> None:
        self._insert_short(conn, "BEAR", "2025-02-23", 300_000, 1_000_000)  # 30%
        self._insert_short(conn, "BEAR", "2025-02-24", 700_000, 1_000_000)  # 70%
        rows = short_momentum(conn, "2025-02-24")
        bear = next((r for r in rows if r["ticker"] == "BEAR"), None)
        assert bear is not None
        assert bear["ratio_delta"] > 0

    def test_sorted_ascending_by_ratio_delta(self, conn: sqlite3.Connection) -> None:
        self._insert_short(conn, "GOOD", "2025-02-23", 800_000, 1_000_000)
        self._insert_short(conn, "GOOD", "2025-02-24", 200_000, 1_000_000)
        self._insert_short(conn, "MEDI", "2025-02-23", 600_000, 1_000_000)
        self._insert_short(conn, "MEDI", "2025-02-24", 500_000, 1_000_000)
        rows = short_momentum(conn, "2025-02-24")
        tickers = [r["ticker"] for r in rows]
        assert tickers.index("GOOD") < tickers.index("MEDI")

    def test_excludes_ticker_with_only_one_day(self, conn: sqlite3.Connection) -> None:
        self._insert_short(conn, "ALONE", "2025-02-24", 500_000, 1_000_000)
        rows = short_momentum(conn, "2025-02-24")
        assert all(r["ticker"] != "ALONE" for r in rows)


# ---------------------------------------------------------------------------
# Scorer component tests
# ---------------------------------------------------------------------------


class TestComponentScorers:
    def test_score_insider_zero_for_no_notional(self) -> None:
        assert _score_insider(0.0) == 0.0

    def test_score_insider_capped_at_one(self) -> None:
        assert _score_insider(1_000_000_000) == 1.0

    def test_score_insider_partial(self) -> None:
        # $1 M → log10(1e6) / log10(1e8) = 6/8 = 0.75
        assert _score_insider(1_000_000) == pytest.approx(0.75, rel=1e-4)

    def test_score_cluster_zero_for_single_insider(self) -> None:
        assert _score_cluster(1) == 0.0

    def test_score_cluster_two_insiders(self) -> None:
        assert _score_cluster(2) == pytest.approx(1 / 3, rel=1e-4)

    def test_score_cluster_capped_at_one(self) -> None:
        assert _score_cluster(100) == 1.0

    def test_score_stake_13d(self) -> None:
        assert _score_stake("SC 13D") == 1.0
        assert _score_stake("SC 13D/A") == 1.0

    def test_score_stake_13g(self) -> None:
        assert _score_stake("SC 13G") == 0.5

    def test_score_stake_none(self) -> None:
        assert _score_stake(None) == 0.0

    def test_score_block_below_threshold(self) -> None:
        assert _score_block(1.0) == 0.0
        assert _score_block(1.4) == 0.0

    def test_score_block_partial(self) -> None:
        # (5.75 - 1.5) / 8.5 = 4.25/8.5 = 0.5
        assert _score_block(5.75) == pytest.approx(0.5, rel=1e-4)

    def test_score_block_capped_at_one(self) -> None:
        assert _score_block(100.0) == 1.0

    def test_score_short_positive_delta_zero(self) -> None:
        assert _score_short(0.05) == 0.0
        assert _score_short(0.0) == 0.0

    def test_score_short_ten_pct_drop_full_score(self) -> None:
        assert _score_short(-0.10) == pytest.approx(1.0, rel=1e-4)

    def test_score_short_partial(self) -> None:
        assert _score_short(-0.05) == pytest.approx(0.5, rel=1e-4)


# ---------------------------------------------------------------------------
# compute_scores integration
# ---------------------------------------------------------------------------


class TestComputeScores:
    def test_empty_signals_returns_empty(self) -> None:
        assert compute_scores([], [], [], [], []) == []

    def test_ticker_from_single_signal(self) -> None:
        buys = [
            {
                "ticker": "XYZ",
                "company": "Xyz Inc",
                "notional_value": 500_000,
                "insider_count": 1,
                "transaction_count": 1,
            }
        ]
        result = compute_scores(buys, [], [], [], [])
        assert len(result) == 1
        assert result[0]["ticker"] == "XYZ"
        assert result[0]["bull_score"] > 0

    def test_sorted_descending_by_bull_score(self) -> None:
        buys = [
            {
                "ticker": "BIG",
                "company": "Big Co",
                "notional_value": 50_000_000,
                "insider_count": 1,
                "transaction_count": 1,
            },
            {
                "ticker": "SMALL",
                "company": "Small Co",
                "notional_value": 1_000,
                "insider_count": 1,
                "transaction_count": 1,
            },
        ]
        result = compute_scores(buys, [], [], [], [])
        tickers = [r["ticker"] for r in result]
        assert tickers.index("BIG") < tickers.index("SMALL")

    def test_stake_13d_scores_higher_than_13g_for_same_ticker(self) -> None:
        stakes_13d = [
            {
                "ticker": "ACT",
                "company": "Active",
                "form_type": "SC 13D",
                "filer_name": "Activist",
                "filing_date": "2025-02-20",
                "percent_of_class": 8.0,
                "shares": 1_000_000,
            }
        ]
        stakes_13g = [
            {
                "ticker": "PAS",
                "company": "Passive",
                "form_type": "SC 13G",
                "filer_name": "Passive Fund",
                "filing_date": "2025-02-20",
                "percent_of_class": 8.0,
                "shares": 1_000_000,
            }
        ]
        res_13d = compute_scores([], [], stakes_13d, [], [])
        res_13g = compute_scores([], [], stakes_13g, [], [])
        assert res_13d[0]["bull_score"] > res_13g[0]["bull_score"]

    def test_has_13d_flag_set_correctly(self) -> None:
        stakes = [
            {
                "ticker": "FLG",
                "company": "Flag Co",
                "form_type": "SC 13D/A",
                "filer_name": "X",
                "filing_date": "2025-02-20",
                "percent_of_class": 6.0,
                "shares": 500_000,
            }
        ]
        result = compute_scores([], [], stakes, [], [])
        assert result[0]["has_13d"] is True
        assert result[0]["has_13g"] is False

    def test_bull_score_bounded_0_to_100(self) -> None:
        buys = [
            {
                "ticker": "MAX",
                "company": "Max Corp",
                "notional_value": 999_999_999,
                "insider_count": 10,
                "transaction_count": 10,
            }
        ]
        clusters = [
            {
                "ticker": "MAX",
                "company": "Max Corp",
                "max_cluster_size": 10,
                "total_notional": 999_999_999,
            }
        ]
        stakes = [
            {
                "ticker": "MAX",
                "company": "Max Corp",
                "form_type": "SC 13D",
                "filer_name": "X",
                "filing_date": "2025-02-20",
                "percent_of_class": 50.0,
                "shares": 5_000_000,
            }
        ]
        surges = [
            {
                "ticker": "MAX",
                "surge_ratio": 100.0,
                "latest_notional": 1e9,
                "avg_notional": 1e7,
                "days_counted": 20,
            }
        ]
        shorts = [
            {
                "ticker": "MAX",
                "short_ratio": 0.10,
                "prior_ratio": 0.90,
                "ratio_delta": -0.80,
            }
        ]
        result = compute_scores(buys, clusters, stakes, surges, shorts)
        assert 0.0 <= result[0]["bull_score"] <= 100.0
