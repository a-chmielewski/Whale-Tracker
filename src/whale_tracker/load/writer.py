"""Idempotent SQL writer for all entity types.

Uses ``INSERT OR REPLACE`` (SQLite) for upserts by primary key.
Rows are written in configurable batches to limit transaction size.
"""

import logging
import sqlite3
from pathlib import Path
from typing import Any

from whale_tracker.config import BATCH_SIZE, get_db_path

logger = logging.getLogger(__name__)


def _get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: Path | None = None) -> None:
    """Create all tables from schema.sql if they don't exist."""
    schema_file = Path(__file__).resolve().parent.parent.parent.parent / "schema.sql"
    assert schema_file.exists(), f"schema.sql not found at {schema_file}"
    sql = schema_file.read_text(encoding="utf-8")
    conn = _get_connection(db_path)
    try:
        conn.executescript(sql)
        conn.commit()
        logger.info("Database initialised at %s", db_path or get_db_path())
    finally:
        conn.close()


def _upsert_batch(
    conn: sqlite3.Connection,
    table: str,
    rows: list[dict[str, Any]],
) -> int:
    """INSERT OR REPLACE a batch of row dicts into *table*.  Returns row count."""
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    col_names = ", ".join(columns)
    sql = f"INSERT OR REPLACE INTO {table} ({col_names}) VALUES ({placeholders})"

    total = 0
    for i in range(0, len(rows), BATCH_SIZE):
        batch = rows[i : i + BATCH_SIZE]
        values = [tuple(row[c] for c in columns) for row in batch]
        conn.executemany(sql, values)
        conn.commit()
        total += len(batch)
    return total


# ── Public write functions ───────────────────────────────────────────────


_REQUIRED_SUBMISSION_FIELDS: tuple[str, ...] = (
    "accession_number",
    "filing_date",
    "form_type",
    "issuer_cik",
)


def write_insider_data(
    submissions: list[dict[str, Any]],
    reporting_owners: list[dict[str, Any]],
    nonderiv_transactions: list[dict[str, Any]],
    nonderiv_holdings: list[dict[str, Any]],
    deriv_transactions: list[dict[str, Any]],
    deriv_holdings: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> dict[str, int]:
    """Write insider-related data.  Returns dict of table → row count."""
    valid_submissions = [
        s for s in submissions if all(s.get(f) for f in _REQUIRED_SUBMISSION_FIELDS)
    ]
    skipped = len(submissions) - len(valid_submissions)
    if skipped:
        logger.warning(
            "Skipping %d submission row(s) with NULL required fields "
            "(accession_number / filing_date / form_type / issuer_cik)",
            skipped,
        )

    conn = _get_connection(db_path)
    try:
        counts = {}
        counts["insider_submissions"] = _upsert_batch(
            conn, "insider_submissions", valid_submissions
        )
        counts["insider_reporting_owners"] = _upsert_batch(
            conn, "insider_reporting_owners", reporting_owners
        )
        counts["insider_nonderiv_transactions"] = _upsert_batch(
            conn, "insider_nonderiv_transactions", nonderiv_transactions
        )
        counts["insider_nonderiv_holdings"] = _upsert_batch(
            conn, "insider_nonderiv_holdings", nonderiv_holdings
        )
        counts["insider_deriv_transactions"] = _upsert_batch(
            conn, "insider_deriv_transactions", deriv_transactions
        )
        counts["insider_deriv_holdings"] = _upsert_batch(
            conn, "insider_deriv_holdings", deriv_holdings
        )
        for table, n in counts.items():
            if n:
                logger.info("Loaded %d rows into %s", n, table)
        return counts
    finally:
        conn.close()


def write_institutional_data(
    filings: list[dict[str, Any]],
    holdings: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> dict[str, int]:
    """Write 13F institutional data.  Returns dict of table → row count."""
    conn = _get_connection(db_path)
    try:
        counts = {}
        counts["institutional_filings"] = _upsert_batch(
            conn, "institutional_filings", filings
        )
        counts["institutional_holdings"] = _upsert_batch(
            conn, "institutional_holdings", holdings
        )
        for table, n in counts.items():
            if n:
                logger.info("Loaded %d rows into %s", n, table)
        return counts
    finally:
        conn.close()


def write_beneficial_ownership(
    filings: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> dict[str, int]:
    """Write 13D/13G beneficial-ownership data."""
    conn = _get_connection(db_path)
    try:
        n = _upsert_batch(conn, "beneficial_ownership_filings", filings)
        if n:
            logger.info("Loaded %d rows into beneficial_ownership_filings", n)
        return {"beneficial_ownership_filings": n}
    finally:
        conn.close()


def write_finra_short_interest(
    rows: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> int:
    conn = _get_connection(db_path)
    try:
        n = _upsert_batch(conn, "finra_short_interest", rows)
        if n:
            logger.info("Loaded %d rows into finra_short_interest", n)
        return n
    finally:
        conn.close()


def write_finra_block_summary(
    rows: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> int:
    conn = _get_connection(db_path)
    try:
        n = _upsert_batch(conn, "finra_block_summary", rows)
        if n:
            logger.info("Loaded %d rows into finra_block_summary", n)
        return n
    finally:
        conn.close()


def get_known_accessions(
    accession_numbers: set[str],
    *,
    db_path: Path | None = None,
) -> set[str]:
    """Return the subset of *accession_numbers* already stored in the DB.

    Checks both ``insider_submissions`` and ``beneficial_ownership_filings``.
    Used to skip re-fetching filings that were already processed on a prior run.
    """
    if not accession_numbers:
        return set()

    placeholders = ", ".join("?" for _ in accession_numbers)
    params = list(accession_numbers)
    conn = _get_connection(db_path)
    try:
        cur = conn.execute(
            f"SELECT accession_number FROM insider_submissions"
            f" WHERE accession_number IN ({placeholders})",
            params,
        )
        known = {row[0] for row in cur.fetchall()}
        cur = conn.execute(
            f"SELECT accession_number FROM beneficial_ownership_filings"
            f" WHERE accession_number IN ({placeholders})",
            params,
        )
        known |= {row[0] for row in cur.fetchall()}
        return known
    finally:
        conn.close()


def record_etl_run(
    mode: str,
    source: str,
    parameter: str,
    status: str,
    rows_loaded: int = 0,
    *,
    db_path: Path | None = None,
) -> None:
    """Insert a row into etl_runs for bookkeeping."""
    conn = _get_connection(db_path)
    try:
        conn.execute(
            "INSERT INTO etl_runs (mode, source, parameter, status, rows_loaded, finished_at) "
            "VALUES (?, ?, ?, ?, ?, datetime('now'))",
            (mode, source, parameter, status, rows_loaded),
        )
        conn.commit()
    finally:
        conn.close()
