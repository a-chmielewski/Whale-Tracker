"""Tests for Form 13F quarterly bulk parser."""

import zipfile
from pathlib import Path

from whale_tracker.transform.sec_13f import Form13FData, parse_13f_zip

COVERPAGE_HEADER = (
    "ACCESSION_NUMBER\tFILING_DATE\tFORM_TYPE\tCIK\tFILING_MANAGER_NAME\t"
    "PERIOD_OF_REPORT\tREPORT_TYPE\tOTHER_MANAGERS_COUNT\tTABLE_ENTRY_TOTAL\t"
    "TABLE_VALUE_TOTAL"
)
COVERPAGE_ROW = (
    "0009876543-25-000001\t2025-02-14\t13F-HR\t777777\tBig Fund LLC\t"
    "2024-12-31\t13F HOLDINGS REPORT\t0\t150\t5000000"
)

INFOTABLE_HEADER = (
    "ACCESSION_NUMBER\tNAMEOFISSUER\tTITLEOFCLASS\tCUSIP\tFIGI\tVALUE\t"
    "SSHPRNAMT\tSSHPRNAMTTYPE\tPUTCALL\tINVESTMENTDISCRETION\tSOLE\tSHARED\tNONE\t"
    "OTHERMANAGER"
)
INFOTABLE_ROW = (
    "0009876543-25-000001\tApple Inc\tCOM\t037833100\t\t123456\t"
    "50000\tSH\t\tSOLE\t50000\t0\t0\t"
)


def _make_13f_zip(tmp_path: Path) -> Path:
    zip_path = tmp_path / "test_form13f.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("COVERPAGE.tsv", f"{COVERPAGE_HEADER}\n{COVERPAGE_ROW}\n")
        zf.writestr("INFOTABLE.tsv", f"{INFOTABLE_HEADER}\n{INFOTABLE_ROW}\n")
    return zip_path


def test_parse_13f_filings(tmp_path: Path) -> None:
    zip_path = _make_13f_zip(tmp_path)
    data = parse_13f_zip(zip_path)

    assert isinstance(data, Form13FData)
    assert len(data.filings) == 1
    f = data.filings[0]
    assert f["accession_number"] == "0009876543-25-000001"
    assert f["form_type"] == "13F-HR"
    assert f["manager_cik"] == "777777"
    assert f["manager_name"] == "Big Fund LLC"
    assert f["table_entry_total"] == 150
    assert f["table_value_total"] == 5000000.0


def test_parse_13f_holdings(tmp_path: Path) -> None:
    zip_path = _make_13f_zip(tmp_path)
    data = parse_13f_zip(zip_path)

    assert len(data.holdings) == 1
    h = data.holdings[0]
    assert h["issuer_name"] == "Apple Inc"
    assert h["cusip"] == "037833100"
    assert h["value_x1000"] == 123456.0
    assert h["shares_or_principal"] == 50000.0
    assert h["shares_or_principal_type"] == "SH"
    assert h["investment_discretion"] == "SOLE"
