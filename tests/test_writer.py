"""Tests for the SQL writer / loader."""

import sqlite3
from pathlib import Path

from whale_tracker.load.writer import (
    get_known_accessions,
    record_etl_run,
    write_beneficial_ownership,
    write_finra_block_summary,
    write_finra_short_interest,
    write_insider_data,
    write_institutional_data,
)


def _count(db_path: Path, table: str) -> int:
    conn = sqlite3.connect(str(db_path))
    n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    conn.close()
    return n


def test_write_insider_data(tmp_db: Path) -> None:
    subs = [
        {
            "accession_number": "A-001",
            "filing_date": "2025-01-15",
            "form_type": "4",
            "issuer_cik": "12345",
            "issuer_name": "Acme",
            "issuer_ticker": "ACME",
            "period_of_report": "2025-01-14",
            "date_of_original": None,
            "no_securities_owned": 0,
            "not_subject_to_section_16": 0,
            "ingest_source": "BULK_345",
            "region": "US",
        }
    ]
    owners = [
        {
            "accession_number": "A-001",
            "owner_cik": "99",
            "owner_name": "Test",
            "is_director": 1,
            "is_officer": 0,
            "is_ten_pct_owner": 0,
            "is_other": 0,
            "officer_title": None,
            "street1": None,
            "street2": None,
            "city": None,
            "state": None,
            "zip_code": None,
        }
    ]
    txns = [
        {
            "accession_number": "A-001",
            "transaction_idx": 1,
            "security_title": "Common",
            "transaction_date": "2025-01-14",
            "deemed_execution_date": None,
            "transaction_code": "P",
            "equity_swap_involved": 0,
            "transaction_shares": 1000,
            "transaction_price": 10.0,
            "transaction_acquired_disposed": "A",
            "shares_owned_after": 5000,
            "direct_or_indirect": "D",
            "nature_of_ownership": None,
        }
    ]

    counts = write_insider_data(subs, owners, txns, [], [], [], db_path=tmp_db)
    assert counts["insider_submissions"] == 1
    assert counts["insider_reporting_owners"] == 1
    assert counts["insider_nonderiv_transactions"] == 1
    assert _count(tmp_db, "insider_submissions") == 1


def test_write_insider_idempotent(tmp_db: Path) -> None:
    sub = {
        "accession_number": "A-002",
        "filing_date": "2025-01-15",
        "form_type": "4",
        "issuer_cik": "12345",
        "issuer_name": "Acme",
        "issuer_ticker": "ACME",
        "period_of_report": "2025-01-14",
        "date_of_original": None,
        "no_securities_owned": 0,
        "not_subject_to_section_16": 0,
        "ingest_source": "BULK_345",
        "region": "US",
    }
    write_insider_data([sub], [], [], [], [], [], db_path=tmp_db)
    write_insider_data([sub], [], [], [], [], [], db_path=tmp_db)
    assert _count(tmp_db, "insider_submissions") == 1


def test_write_institutional_data(tmp_db: Path) -> None:
    filings = [
        {
            "accession_number": "F-001",
            "filing_date": "2025-02-14",
            "form_type": "13F-HR",
            "manager_cik": "777",
            "manager_name": "Big Fund",
            "period_of_report": "2024-12-31",
            "report_type": "13F HOLDINGS REPORT",
            "other_managers_count": 0,
            "table_entry_total": 1,
            "table_value_total": 100000.0,
            "ingest_source": "BULK_13F",
            "region": "US",
        }
    ]
    holdings = [
        {
            "accession_number": "F-001",
            "holding_idx": 1,
            "issuer_name": "Apple",
            "title_of_class": "COM",
            "cusip": "037833100",
            "figi": None,
            "value_x1000": 100000.0,
            "shares_or_principal": 50000,
            "shares_or_principal_type": "SH",
            "put_call": None,
            "investment_discretion": "SOLE",
            "voting_authority_sole": 50000,
            "voting_authority_shared": 0,
            "voting_authority_none": 0,
            "other_manager": None,
        }
    ]

    counts = write_institutional_data(filings, holdings, db_path=tmp_db)
    assert counts["institutional_filings"] == 1
    assert counts["institutional_holdings"] == 1


def test_write_beneficial_ownership(tmp_db: Path) -> None:
    bo = [
        {
            "accession_number": "B-001",
            "filing_date": "2025-02-20",
            "form_type": "SC 13D",
            "filer_cik": "555",
            "filer_name": "Activist",
            "issuer_cik": "666",
            "issuer_name": "Target",
            "issuer_ticker": "TGT",
            "date_of_event": None,
            "shares_beneficially_owned": 15000000,
            "percent_of_class": 7.5,
            "ingest_source": "EDGAR_DAILY",
            "region": "US",
        }
    ]
    counts = write_beneficial_ownership(bo, db_path=tmp_db)
    assert counts["beneficial_ownership_filings"] == 1


def test_write_finra(tmp_db: Path) -> None:
    short = [
        {
            "report_date": "2025-02-20",
            "symbol": "AAPL",
            "short_volume": 500,
            "short_exempt_volume": 10,
            "total_volume": 1000,
            "ingest_source": "FINRA",
        }
    ]
    n = write_finra_short_interest(short, db_path=tmp_db)
    assert n == 1
    assert _count(tmp_db, "finra_short_interest") == 1

    block = [
        {
            "trade_date": "2025-02-20",
            "symbol": "MSFT",
            "total_trades": 5,
            "total_shares": 10000,
            "total_notional": 250000,
            "ingest_source": "FINRA",
        }
    ]
    n = write_finra_block_summary(block, db_path=tmp_db)
    assert n == 1


def test_record_etl_run(tmp_db: Path) -> None:
    record_etl_run("quarterly", "345", "2025-Q4", "completed", 100, db_path=tmp_db)
    assert _count(tmp_db, "etl_runs") == 1


def test_get_known_accessions_empty_db(tmp_db: Path) -> None:
    result = get_known_accessions({"A-999", "B-999"}, db_path=tmp_db)
    assert result == set()


def test_get_known_accessions_empty_input(tmp_db: Path) -> None:
    result = get_known_accessions(set(), db_path=tmp_db)
    assert result == set()


def test_get_known_accessions_insider(tmp_db: Path) -> None:
    sub = {
        "accession_number": "A-010",
        "filing_date": "2025-01-15",
        "form_type": "4",
        "issuer_cik": "12345",
        "issuer_name": "Acme",
        "issuer_ticker": "ACME",
        "period_of_report": "2025-01-14",
        "date_of_original": None,
        "no_securities_owned": 0,
        "not_subject_to_section_16": 0,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }
    write_insider_data([sub], [], [], [], [], [], db_path=tmp_db)

    assert get_known_accessions({"A-010", "A-011"}, db_path=tmp_db) == {"A-010"}
    assert get_known_accessions({"A-011"}, db_path=tmp_db) == set()


def test_get_known_accessions_beneficial_ownership(tmp_db: Path) -> None:
    bo = {
        "accession_number": "B-010",
        "filing_date": "2025-02-20",
        "form_type": "SC 13G",
        "filer_cik": "555",
        "filer_name": "Fund",
        "issuer_cik": "666",
        "issuer_name": "Target",
        "issuer_ticker": "TGT",
        "date_of_event": None,
        "shares_beneficially_owned": 5000000,
        "percent_of_class": 6.0,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }
    write_beneficial_ownership([bo], db_path=tmp_db)

    assert get_known_accessions({"B-010", "B-011"}, db_path=tmp_db) == {"B-010"}


def test_get_known_accessions_both_tables(tmp_db: Path) -> None:
    sub = {
        "accession_number": "A-020",
        "filing_date": "2025-03-01",
        "form_type": "4",
        "issuer_cik": "12345",
        "issuer_name": "Acme",
        "issuer_ticker": "ACME",
        "period_of_report": "2025-02-28",
        "date_of_original": None,
        "no_securities_owned": 0,
        "not_subject_to_section_16": 0,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }
    bo = {
        "accession_number": "B-020",
        "filing_date": "2025-03-01",
        "form_type": "SC 13D",
        "filer_cik": "777",
        "filer_name": "Activist",
        "issuer_cik": "888",
        "issuer_name": "Corp",
        "issuer_ticker": "CORP",
        "date_of_event": None,
        "shares_beneficially_owned": 8000000,
        "percent_of_class": 8.0,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }
    write_insider_data([sub], [], [], [], [], [], db_path=tmp_db)
    write_beneficial_ownership([bo], db_path=tmp_db)

    result = get_known_accessions({"A-020", "B-020", "C-999"}, db_path=tmp_db)
    assert result == {"A-020", "B-020"}
