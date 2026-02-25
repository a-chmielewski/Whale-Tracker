"""Extract SEC Form 13F (institutional holdings) quarterly bulk ZIP files."""

import logging
from pathlib import Path

from whale_tracker.config import get_cache_dir
from whale_tracker.constants import (
    MONTH_RANGES_13F,
    SEC_13F_BASE_URL,
    SEC_13F_DATE_RANGE_START_YEAR,
    SEC_13F_ZIP_PATTERN_LEGACY,
)
from whale_tracker.extract.base import download_file

logger = logging.getLogger(__name__)


def build_url(year: int, quarter: int) -> str:
    """Build the download URL for a given (year, quarter).

    Handles the naming switch from ``YYYYqN_form13f.zip`` (pre-2024)
    to ``DDmonYYYY-DDmonYYYY_form13f.zip`` (2024+).
    """
    if year < SEC_13F_DATE_RANGE_START_YEAR:
        filename = SEC_13F_ZIP_PATTERN_LEGACY.format(year=year, quarter=quarter)
    else:
        start_tpl, end_tpl = MONTH_RANGES_13F[quarter]
        prev_year = year - 1
        start = start_tpl.format(year=year, prev_year=prev_year)
        end = end_tpl.format(year=year, prev_year=prev_year)

        # Handle Feb end-of-month (28 or 29) — SEC uses "28feb" in the filename
        filename = f"{start}-{end}_form13f.zip"
    return f"{SEC_13F_BASE_URL}/{filename}"


def download_13f(year: int, quarter: int, *, force: bool = False) -> Path:
    """Download one quarterly Form 13F ZIP.  Returns path to the cached ZIP."""
    url = build_url(year, quarter)
    dest = get_cache_dir() / "13f" / f"{year}q{quarter}_form13f.zip"
    return download_file(url, dest, force=force)


def download_range(
    start_year: int,
    start_quarter: int,
    end_year: int,
    end_quarter: int,
    *,
    force: bool = False,
) -> list[Path]:
    """Download Form 13F ZIPs for a range of quarters."""
    paths: list[Path] = []
    year, qtr = start_year, start_quarter
    while (year, qtr) <= (end_year, end_quarter):
        try:
            p = download_13f(year, qtr, force=force)
            paths.append(p)
        except Exception:
            logger.exception("Failed to download 13F for %dQ%d", year, qtr)
        qtr += 1
        if qtr > 4:
            qtr = 1
            year += 1
    return paths
