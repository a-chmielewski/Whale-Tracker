"""SQL query functions for bull-run signal detection.

Each function accepts a ``sqlite3.Connection``, an *end_date* string
(``YYYY-MM-DD``), and a *lookback_days* integer.  All functions return
``list[dict]`` with column names matching the SQL aliases.
"""

import sqlite3
from datetime import date, timedelta


def _start_date(end_date: str, lookback_days: int) -> str:
    """Return the ISO start-date string for a backward-looking window."""
    d = date.fromisoformat(end_date)
    return (d - timedelta(days=lookback_days)).isoformat()


def _rows(cursor: sqlite3.Cursor) -> list[dict]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


# ---------------------------------------------------------------------------
# Signal 1 — Insider open-market purchases
# ---------------------------------------------------------------------------


def insider_buys(
    conn: sqlite3.Connection,
    end_date: str,
    lookback_days: int = 7,
) -> list[dict]:
    """Open-market insider purchases (transaction_code='P') in the lookback window.

    Returns one row per ticker aggregating total notional value and the number
    of distinct insiders who bought.  Only transactions where price > 0 and
    shares are recorded are included so that notional is meaningful.

    Columns: ticker, company, notional_value, insider_count, transaction_count
    """
    start = _start_date(end_date, lookback_days)
    sql = """
        SELECT
            s.issuer_ticker                                               AS ticker,
            s.issuer_name                                                 AS company,
            COALESCE(SUM(t.transaction_shares * t.transaction_price), 0.0) AS notional_value,
            COUNT(DISTINCT r.owner_cik)                                   AS insider_count,
            COUNT(*)                                                      AS transaction_count
        FROM insider_nonderiv_transactions t
        JOIN insider_submissions        s ON t.accession_number = s.accession_number
        JOIN insider_reporting_owners   r ON t.accession_number = r.accession_number
        WHERE t.transaction_code             = 'P'
          AND t.transaction_acquired_disposed = 'A'
          AND t.transaction_date   BETWEEN :start AND :end
          AND s.issuer_ticker      IS NOT NULL
          AND s.issuer_ticker      != ''
          AND UPPER(s.issuer_ticker) != 'NONE'
          AND t.transaction_shares IS NOT NULL
          AND t.transaction_price  IS NOT NULL
          AND t.transaction_price  > 0
        GROUP BY s.issuer_ticker, s.issuer_name
        ORDER BY notional_value DESC
    """
    return _rows(conn.execute(sql, {"start": start, "end": end_date}))


# ---------------------------------------------------------------------------
# Signal 2 — Cluster insider buying (2+ distinct insiders, same ticker, same day)
# ---------------------------------------------------------------------------


def cluster_buys(
    conn: sqlite3.Connection,
    end_date: str,
    lookback_days: int = 7,
    min_insiders: int = 2,
) -> list[dict]:
    """Tickers where 2+ distinct insiders purchased on the same calendar day.

    The CTE counts distinct buyers per (ticker, transaction_date).  The outer
    query keeps only tickers where at least one day hit the threshold and
    returns the maximum single-day cluster size and total notional over the
    whole lookback window.

    Columns: ticker, company, max_cluster_size, total_notional
    """
    start = _start_date(end_date, lookback_days)
    sql = """
        WITH daily_clusters AS (
            SELECT
                s.issuer_ticker                                          AS ticker,
                s.issuer_name                                            AS company,
                t.transaction_date                                       AS anchor_date,
                COUNT(DISTINCT r.owner_cik)                              AS day_insiders,
                SUM(t.transaction_shares * t.transaction_price)          AS day_notional
            FROM insider_nonderiv_transactions t
            JOIN insider_submissions        s ON t.accession_number = s.accession_number
            JOIN insider_reporting_owners   r ON t.accession_number = r.accession_number
            WHERE t.transaction_code             = 'P'
              AND t.transaction_acquired_disposed = 'A'
              AND t.transaction_date   BETWEEN :start AND :end
              AND s.issuer_ticker      IS NOT NULL
              AND s.issuer_ticker      != ''
              AND UPPER(s.issuer_ticker) != 'NONE'
              AND t.transaction_shares IS NOT NULL
              AND t.transaction_price  IS NOT NULL
              AND t.transaction_price  > 0
            GROUP BY s.issuer_ticker, s.issuer_name, t.transaction_date
        )
        SELECT
            ticker,
            company,
            MAX(day_insiders)   AS max_cluster_size,
            SUM(day_notional)   AS total_notional
        FROM daily_clusters
        WHERE day_insiders >= :min_insiders
        GROUP BY ticker, company
        ORDER BY max_cluster_size DESC, total_notional DESC
    """
    return _rows(
        conn.execute(
            sql, {"start": start, "end": end_date, "min_insiders": min_insiders}
        )
    )


# ---------------------------------------------------------------------------
# Signal 3 — New large-stake filings (SC 13D / SC 13G)
# ---------------------------------------------------------------------------


def new_large_stakes(
    conn: sqlite3.Connection,
    end_date: str,
    lookback_days: int = 7,
) -> list[dict]:
    """SC 13D and SC 13G filings in the lookback window.

    SC 13D (activist/aggressive) is ranked ahead of SC 13G (passive) because
    it implies a higher-conviction ownership position.  When multiple rows
    exist for the same ticker the scorer will favour 13D over 13G.

    Columns: ticker, company, filer_name, form_type, filing_date,
             percent_of_class, shares
    """
    start = _start_date(end_date, lookback_days)
    # issuer_ticker may be NULL because EDGAR SGML headers omit the <TICKER>
    # field for subject companies.  Fall back to the ticker stored on any
    # matching insider_submissions row for the same issuer CIK.
    sql = """
        WITH cik_tickers AS (
            SELECT issuer_cik, issuer_ticker
            FROM   insider_submissions
            WHERE  issuer_ticker IS NOT NULL
              AND  issuer_ticker != ''
            GROUP BY issuer_cik
        )
        SELECT
            COALESCE(b.issuer_ticker, ct.issuer_ticker)  AS ticker,
            b.issuer_name                                AS company,
            b.filer_name,
            b.form_type,
            b.filing_date,
            b.percent_of_class,
            b.shares_beneficially_owned                  AS shares
        FROM beneficial_ownership_filings b
        LEFT JOIN cik_tickers ct ON b.issuer_cik = ct.issuer_cik
        WHERE b.filing_date BETWEEN :start AND :end
          AND COALESCE(b.issuer_ticker, ct.issuer_ticker) IS NOT NULL
          AND COALESCE(b.issuer_ticker, ct.issuer_ticker) != ''
          AND UPPER(COALESCE(b.issuer_ticker, ct.issuer_ticker)) != 'NONE'
          AND b.form_type IN ('SC 13D', 'SC 13D/A', 'SC 13G', 'SC 13G/A')
        ORDER BY
            CASE WHEN b.form_type LIKE 'SC 13D%' THEN 0 ELSE 1 END,
            b.filing_date DESC
    """
    return _rows(conn.execute(sql, {"start": start, "end": end_date}))


# ---------------------------------------------------------------------------
# Signal 4 — Block trade volume surge
# ---------------------------------------------------------------------------

# Minimum baseline shares/day to exclude micro-cap noise when using the
# RegSHO volume fallback.  500 K shares/day keeps mid/large-caps only.
_MIN_BASELINE_VOL: int = 500_000


def block_surge(
    conn: sqlite3.Connection,
    end_date: str,
    baseline_days: int = 20,
) -> list[dict]:
    """Tickers with an unusual trading-volume surge relative to their
    trailing *baseline_days* average.

    Primary source: ``finra_block_summary`` (FINRA OTC per-ticker block data).
    Fallback: ``finra_short_interest`` total_volume (RegSHO consolidated daily
    volume), used automatically when ``finra_block_summary`` has no rows.
    The fallback filters out micro-caps (baseline avg < 500 K shares/day) to
    reduce noise.

    Columns: ticker, latest_notional, avg_notional, surge_ratio, days_counted
    """
    offset = f"-{baseline_days} days"

    # --- Primary: per-ticker FINRA block summary data ---
    block_sql = """
        WITH most_recent_date AS (
            SELECT MAX(trade_date) AS latest_date
            FROM   finra_block_summary
            WHERE  trade_date <= :end_date
        ),
        latest AS (
            SELECT symbol AS ticker, total_notional AS latest_notional
            FROM   finra_block_summary
            WHERE  trade_date = (SELECT latest_date FROM most_recent_date)
        ),
        baseline AS (
            SELECT
                symbol                  AS ticker,
                AVG(total_notional)     AS avg_notional,
                COUNT(*)                AS days_counted
            FROM   finra_block_summary
            WHERE  trade_date <  (SELECT latest_date FROM most_recent_date)
              AND  trade_date >= DATE((SELECT latest_date FROM most_recent_date), :offset)
            GROUP BY symbol
        )
        SELECT
            l.ticker,
            l.latest_notional,
            b.avg_notional,
            CAST(l.latest_notional AS REAL) / NULLIF(b.avg_notional, 0) AS surge_ratio,
            b.days_counted
        FROM  latest   l
        JOIN  baseline b ON l.ticker = b.ticker
        WHERE b.avg_notional > 0
          AND CAST(l.latest_notional AS REAL) / b.avg_notional >= 1.5
        ORDER BY surge_ratio DESC
    """
    rows = _rows(conn.execute(block_sql, {"end_date": end_date, "offset": offset}))
    if rows:
        return rows

    # --- Fallback: RegSHO total_volume surge from finra_short_interest ---
    volume_sql = """
        WITH most_recent_date AS (
            SELECT MAX(report_date) AS latest_date
            FROM   finra_short_interest
            WHERE  report_date <= :end_date
        ),
        latest AS (
            SELECT symbol AS ticker, total_volume AS latest_notional
            FROM   finra_short_interest
            WHERE  report_date = (SELECT latest_date FROM most_recent_date)
        ),
        baseline AS (
            SELECT
                symbol                  AS ticker,
                AVG(total_volume)       AS avg_notional,
                COUNT(*)                AS days_counted
            FROM   finra_short_interest
            WHERE  report_date <  (SELECT latest_date FROM most_recent_date)
              AND  report_date >= DATE((SELECT latest_date FROM most_recent_date), :offset)
            GROUP BY symbol
            HAVING COUNT(*) >= 5
        )
        SELECT
            l.ticker,
            l.latest_notional,
            b.avg_notional,
            CAST(l.latest_notional AS REAL) / NULLIF(b.avg_notional, 0) AS surge_ratio,
            b.days_counted
        FROM  latest   l
        JOIN  baseline b ON l.ticker = b.ticker
        WHERE b.avg_notional >= :min_vol
          AND CAST(l.latest_notional AS REAL) / b.avg_notional >= 1.5
        ORDER BY surge_ratio DESC
    """
    return _rows(
        conn.execute(
            volume_sql,
            {"end_date": end_date, "offset": offset, "min_vol": _MIN_BASELINE_VOL},
        )
    )


# ---------------------------------------------------------------------------
# Signal 5 — Short-interest momentum (dropping short ratio = bullish)
# ---------------------------------------------------------------------------


def short_momentum(
    conn: sqlite3.Connection,
    end_date: str,
) -> list[dict]:
    """Short-sale volume ratio and its day-over-day delta for *end_date*.

    short_ratio  = short_volume / total_volume
    ratio_delta  = latest ratio − prior-day ratio  (negative value is bullish)

    Only tickers with data for both the latest available day and the day before
    are included.  Results are sorted by ratio_delta ascending so the most
    improved tickers appear first.

    Columns: ticker, short_ratio, prior_ratio, ratio_delta
    """
    sql = """
        WITH ranked AS (
            SELECT
                symbol                                                   AS ticker,
                report_date,
                CAST(short_volume AS REAL) / NULLIF(total_volume, 0)    AS short_ratio,
                ROW_NUMBER() OVER (
                    PARTITION BY symbol ORDER BY report_date DESC
                )                                                        AS rn
            FROM finra_short_interest
            WHERE report_date <= :end_date
              AND total_volume > 0
        ),
        today_row AS (
            SELECT ticker, short_ratio FROM ranked WHERE rn = 1
        ),
        prior_row AS (
            SELECT ticker, short_ratio AS prior_ratio FROM ranked WHERE rn = 2
        )
        SELECT
            t.ticker,
            ROUND(t.short_ratio,            4) AS short_ratio,
            ROUND(p.prior_ratio,            4) AS prior_ratio,
            ROUND(t.short_ratio - p.prior_ratio, 4) AS ratio_delta
        FROM today_row t
        JOIN prior_row p ON t.ticker = p.ticker
        WHERE t.short_ratio IS NOT NULL
          AND p.prior_ratio IS NOT NULL
        ORDER BY ratio_delta ASC
    """
    return _rows(conn.execute(sql, {"end_date": end_date}))
