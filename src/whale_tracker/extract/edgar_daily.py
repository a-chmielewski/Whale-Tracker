"""Extract filings from the SEC EDGAR daily index for a given date.

The daily index lives at:
  https://www.sec.gov/Archives/edgar/daily-index/{year}/QTR{q}/form.YYYYMMDD.idx

It is a fixed-width / pipe-delimited text file whose rows list every filing
submitted that day, with columns: Form Type, Company Name, CIK, Date Filed,
Filename (relative path to the filing on EDGAR).

This module:
1. Downloads the daily index for a date.
2. Filters rows by form type (Form 4, 13D, 13G, etc.).
3. Returns a list of filing metadata dicts, each with a full URL to the filing.
"""

import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from whale_tracker.config import get_cache_dir
from whale_tracker.constants import (
    DAILY_FORM_TYPES_ALL,
    DAILY_FORM_TYPES_BENEFICIAL,
    DAILY_FORM_TYPES_INSIDER,
    EDGAR_ARCHIVES_BASE,
    EDGAR_DAILY_INDEX_BASE,
    QUARTER_MONTHS,
)
from whale_tracker.extract.base import download_file, fetch_text

logger = logging.getLogger(__name__)


@dataclass
class DailyFiling:
    form_type: str
    company_name: str
    cik: str
    date_filed: str
    filename: str  # relative path on EDGAR, e.g. "edgar/data/12345/0001234-25-000001.txt"
    filing_url: str = field(init=False)

    def __post_init__(self) -> None:
        self.filing_url = f"{EDGAR_ARCHIVES_BASE}/{self.filename}"


def _index_url_for_date(d: date) -> str:
    """Build the EDGAR daily-index URL for a given date.

    The SEC organises daily indexes by year and quarter:
      .../daily-index/{year}/QTR{q}/form.YYYYMMDD.idx
    """
    qtr = QUARTER_MONTHS[d.month]
    suffix = d.strftime("%Y%m%d")
    return f"{EDGAR_DAILY_INDEX_BASE}/{d.year}/{qtr}/form.{suffix}.idx"


def _parse_index(text: str, form_types: set[str] | None = None) -> list[DailyFiling]:
    """Parse the fixed-width EDGAR daily index text and filter by form type.

    The index starts with a header block (lines starting with dashes or
    containing the column labels).  Data lines have fixed-width columns
    separated by whitespace; the last column (Filename) may contain a path.
    """
    filings: list[DailyFiling] = []
    in_data = False

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        # Header ends with a line of dashes
        if stripped.startswith("---"):
            in_data = True
            continue
        if not in_data:
            continue

        # Fixed-width: Form Type (0-12), Company Name (12-74), CIK (74-86),
        # Date Filed (86-98), Filename (98+).  Widths vary slightly; use split
        # on the last 3 fields and the first field to be more robust.
        parts = stripped.split()
        if len(parts) < 5:
            continue

        # Filename is always the last token (a path with no spaces)
        filename = parts[-1]
        date_filed = parts[-2]
        cik = parts[-3]

        # Form type may have spaces (e.g. "SC 13D/A") — everything before CIK
        # minus company name.  Strategy: company name is hard to isolate, so
        # use the known fixed-width approach.
        form_type = line[:12].strip()
        company_name = line[12:74].strip()

        if form_types and form_type not in form_types:
            continue

        filings.append(
            DailyFiling(
                form_type=form_type,
                company_name=company_name,
                cik=cik.strip(),
                date_filed=date_filed.strip(),
                filename=filename.strip(),
            )
        )

    return filings


def fetch_daily_index(
    d: date,
    *,
    form_types: set[str] | None = None,
    cache: bool = True,
) -> list[DailyFiling]:
    """Fetch and parse the EDGAR daily index for *d*.

    Parameters
    ----------
    d : date
        Calendar date to fetch.
    form_types : set[str] | None
        If given, only return filings whose form type is in this set.
        Defaults to all insider + beneficial ownership types.
    cache : bool
        If True (default), cache the index file locally to avoid re-downloading.

    Returns
    -------
    list[DailyFiling]
    """
    if form_types is None:
        form_types = DAILY_FORM_TYPES_ALL

    url = _index_url_for_date(d)

    if cache:
        dest = (
            get_cache_dir()
            / "edgar_daily"
            / str(d.year)
            / f"form.{d.strftime('%Y%m%d')}.idx"
        )
        if dest.exists():
            logger.info("Cache hit for daily index %s", d)
            text = dest.read_text(encoding="utf-8", errors="replace")
        else:
            text = fetch_text(url)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
    else:
        text = fetch_text(url)

    filings = _parse_index(text, form_types)
    logger.info(
        "Daily index %s: %d filings matched (of types %s)",
        d,
        len(filings),
        ", ".join(sorted(form_types)),
    )
    return filings


def fetch_filing_content(filing: DailyFiling) -> str:
    """Fetch the raw text content of a single EDGAR filing."""
    return fetch_text(filing.filing_url)
