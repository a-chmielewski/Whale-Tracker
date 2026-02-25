"""Transform layer for FINRA data.

For FINRA, the extract modules (extract/finra.py) already return
pre-normalised dicts that match the schema.  This module provides
validation and any additional normalisation if needed.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


def validate_short_interest(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate and clean short-interest / short-volume rows."""
    valid: list[dict[str, Any]] = []
    for row in rows:
        if not row.get("symbol"):
            continue
        if row.get("total_volume") is not None and row["total_volume"] < 0:
            logger.debug("Negative total_volume for %s — skipping", row["symbol"])
            continue
        valid.append(row)
    return valid


def validate_block_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate and clean block-summary rows."""
    valid: list[dict[str, Any]] = []
    for row in rows:
        if not row.get("symbol"):
            continue
        valid.append(row)
    return valid
