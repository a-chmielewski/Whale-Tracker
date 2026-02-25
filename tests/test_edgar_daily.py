"""Tests for EDGAR daily index parser."""

from datetime import date

from whale_tracker.extract.edgar_daily import _index_url_for_date, _parse_index

SAMPLE_INDEX = """\
Form Type   Company Name                                                          CIK         Date Filed  Filename
--------------------------------------------------------------------------------------------------------------------------
4           ACME CORP                                                             0000012345  2025-02-20  edgar/data/12345/0001234-25-000001.txt
4/A         BETA INC                                                              0000067890  2025-02-20  edgar/data/67890/0001234-25-000002.txt
SC 13D      GAMMA HOLDINGS LLC                                                    0000011111  2025-02-20  edgar/data/11111/0001234-25-000003.txt
10-K        DELTA CORP                                                            0000022222  2025-02-20  edgar/data/22222/0001234-25-000004.txt
"""


def test_parse_index_all_types() -> None:
    from whale_tracker.constants import DAILY_FORM_TYPES_ALL

    filings = _parse_index(SAMPLE_INDEX, form_types=DAILY_FORM_TYPES_ALL)
    # Should pick up 4, 4/A and SC 13D but not 10-K
    assert len(filings) == 3
    form_types = {f.form_type for f in filings}
    assert "4" in form_types
    assert "4/A" in form_types
    assert "SC 13D" in form_types


def test_parse_index_filter_insider_only() -> None:
    filings = _parse_index(SAMPLE_INDEX, form_types={"4", "4/A"})
    assert len(filings) == 2


def test_parse_index_filing_url() -> None:
    filings = _parse_index(SAMPLE_INDEX, form_types={"4"})
    assert len(filings) == 1
    assert filings[0].filing_url.startswith("https://www.sec.gov/Archives/")
    assert "12345" in filings[0].filing_url


def test_index_url_for_date() -> None:
    url = _index_url_for_date(date(2025, 2, 20))
    assert "2025" in url
    assert "QTR1" in url
    assert "form.20250220.idx" in url
