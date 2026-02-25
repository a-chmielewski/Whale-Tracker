"""Extract daily FINRA data: block-trade summary and short interest.

FINRA provides a public Query API (https://developer.finra.org/).

- **Short Interest / Short Sale Volume:** Available via the FINRA data API.
  ``/data/group/otcMarket/name/consolidatedShortInterest``
- **Block summary:** Published under OTC transparency; the exact endpoint
  may change — the code probes the standard path and falls back gracefully.

Both datasets are requested for a single date and returned as JSON.
"""

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import requests

from whale_tracker.config import FINRA_API_KEY, get_cache_dir
from whale_tracker.extract.base import rate_limit

logger = logging.getLogger(__name__)

FINRA_API_BASE = "https://api.finra.org/data/group/otcMarket/name"
FINRA_SHORT_VOLUME_URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{ymd}.txt"

_HEADERS: dict[str, str] = {"Accept": "application/json"}
if FINRA_API_KEY:
    _HEADERS["Authorization"] = f"Bearer {FINRA_API_KEY}"


def _cache_path(subdir: str, d: date, suffix: str) -> Path:
    return get_cache_dir() / "finra" / subdir / f"{d.isoformat()}{suffix}"


# ── Short Sale Volume (RegSHO daily file — free, no auth) ───────────────


def fetch_short_sale_volume(d: date, *, force: bool = False) -> list[dict[str, Any]]:
    """Download the FINRA/RegSHO daily short-sale volume file for *d*.

    The file is a pipe-delimited text file published at a predictable URL:
    ``https://cdn.finra.org/equity/regsho/daily/CNMSshvol{YYYYMMDD}.txt``

    Returns a list of dicts with keys: report_date, symbol, short_volume,
    short_exempt_volume, total_volume.
    """
    ymd = d.strftime("%Y%m%d")
    url = FINRA_SHORT_VOLUME_URL.format(ymd=ymd)
    cache_file = _cache_path("short_volume", d, ".txt")

    if cache_file.exists() and not force:
        logger.info("Cache hit: FINRA short volume %s", d)
        text = cache_file.read_text(encoding="utf-8", errors="replace")
    else:
        rate_limit()
        logger.info("Fetching FINRA short volume for %s", d)
        resp = requests.get(url, timeout=60)
        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (403, 404):
                logger.info(
                    "FINRA short volume not available for %s (HTTP %s)"
                    " — likely a non-trading day, skipping",
                    d,
                    status,
                )
                return []
            raise
        text = resp.text
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(text, encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        if line.startswith("Date") or not line.strip():
            continue
        parts = line.split("|")
        if len(parts) < 5:
            continue
        try:
            rows.append(
                {
                    "report_date": d.isoformat(),
                    "symbol": parts[1].strip(),
                    "short_volume": float(parts[2]),
                    "short_exempt_volume": float(parts[3]),
                    "total_volume": float(parts[4]),
                    "ingest_source": "FINRA",
                }
            )
        except (ValueError, IndexError):
            logger.debug("Bad FINRA short volume line: %s", line)
    logger.info("Parsed %d short-volume rows for %s", len(rows), d)
    return rows


# ── Block Summary (FINRA Query API) ─────────────────────────────────────


def fetch_block_summary(d: date, *, force: bool = False) -> list[dict[str, Any]]:
    """Fetch block-trade summary from the FINRA Query API for *d*.

    The FINRA OTC Transparency data publishes block summary with a delay.
    If the API is unavailable or the dataset is not found, returns an empty list.
    """
    cache_file = _cache_path("block_summary", d, ".json")

    if cache_file.exists() and not force:
        logger.info("Cache hit: FINRA block summary %s", d)
        return json.loads(cache_file.read_text(encoding="utf-8"))

    url = f"{FINRA_API_BASE}/blocksSummary"
    params: dict[str, str | int] = {
        "compareFilters": json.dumps(
            [
                {
                    "fieldName": "tradeReportDate",
                    "fieldValue": d.isoformat(),
                    "compareType": "EQUAL",
                }
            ]
        ),
        "limit": 5000,
        "offset": 0,
    }

    rows: list[dict[str, Any]] = []
    try:
        rate_limit()
        logger.info("Fetching FINRA block summary for %s", d)
        resp = requests.get(url, params=params, headers=_HEADERS, timeout=60)
        resp.raise_for_status()
        raw = resp.json()

        for rec in raw:
            rows.append(
                {
                    "trade_date": d.isoformat(),
                    "symbol": rec.get("symbolCode", rec.get("symbol", "")),
                    "total_trades": rec.get("totalNbOfTrades"),
                    "total_shares": rec.get("totalQuantity"),
                    "total_notional": rec.get("totalNotional"),
                    "ingest_source": "FINRA",
                }
            )

        if rows:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(rows, default=str), encoding="utf-8")
        logger.info("Parsed %d block-summary rows for %s", len(rows), d)

    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        logger.warning(
            "FINRA block summary HTTP %s for %s — returning empty",
            status,
            d,
        )
    except Exception:
        logger.warning("FINRA block summary failed for %s", d, exc_info=True)

    return rows
