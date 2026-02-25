"""Extract SEC Form 345 (insider transactions) quarterly bulk ZIP files."""

import logging
from pathlib import Path

from whale_tracker.config import get_cache_dir
from whale_tracker.constants import SEC_345_BASE_URL, SEC_345_ZIP_PATTERN
from whale_tracker.extract.base import download_file

logger = logging.getLogger(__name__)


def build_url(year: int, quarter: int) -> str:
    filename = SEC_345_ZIP_PATTERN.format(year=year, quarter=quarter)
    return f"{SEC_345_BASE_URL}/{filename}"


def download_345(year: int, quarter: int, *, force: bool = False) -> Path:
    """Download one quarterly Form 345 ZIP.  Returns path to the cached ZIP."""
    url = build_url(year, quarter)
    dest = get_cache_dir() / "345" / f"{year}q{quarter}_form345.zip"
    return download_file(url, dest, force=force)


def download_range(
    start_year: int,
    start_quarter: int,
    end_year: int,
    end_quarter: int,
    *,
    force: bool = False,
) -> list[Path]:
    """Download Form 345 ZIPs for a range of quarters.  Returns list of paths."""
    paths: list[Path] = []
    year, qtr = start_year, start_quarter
    while (year, qtr) <= (end_year, end_quarter):
        try:
            p = download_345(year, qtr, force=force)
            paths.append(p)
        except Exception:
            logger.exception("Failed to download 345 for %dQ%d", year, qtr)
        qtr += 1
        if qtr > 4:
            qtr = 1
            year += 1
    return paths
