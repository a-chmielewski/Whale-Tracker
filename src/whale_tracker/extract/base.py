"""Shared HTTP download helpers with rate limiting, caching and retries."""

import logging
import time
from pathlib import Path

import requests

from whale_tracker.config import SEC_REQUEST_DELAY, SEC_USER_AGENT, get_cache_dir

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_FACTOR = 2  # seconds: 2, 4, 8


def _get_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    return session


_session: requests.Session | None = None


def get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = _get_session()
    return _session


def rate_limit() -> None:
    """Sleep to respect SEC fair-access rate limit."""
    time.sleep(SEC_REQUEST_DELAY)


def download_file(
    url: str,
    dest: Path,
    *,
    force: bool = False,
    session: requests.Session | None = None,
) -> Path:
    """Download *url* to *dest*, with caching, retries and rate limiting.

    Returns the path to the downloaded file.  If *dest* already exists and
    *force* is False the download is skipped and the cached path is returned.
    """
    if dest.exists() and not force:
        logger.info("Cache hit: %s", dest)
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    sess = session or get_session()

    for attempt in range(1, MAX_RETRIES + 1):
        rate_limit()
        try:
            logger.info("Downloading %s (attempt %d/%d)", url, attempt, MAX_RETRIES)
            resp = sess.get(url, timeout=120, stream=True)
            resp.raise_for_status()

            with open(dest, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    fh.write(chunk)

            logger.info("Saved %s (%d bytes)", dest, dest.stat().st_size)
            return dest

        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 429 or (status is not None and status >= 500):
                wait = BACKOFF_FACTOR ** attempt
                logger.warning("HTTP %s for %s — retrying in %ds", status, url, wait)
                time.sleep(wait)
                continue
            logger.error("HTTP %s for %s — not retryable", status, url)
            raise

        except requests.ConnectionError:
            wait = BACKOFF_FACTOR ** attempt
            logger.warning("Connection error for %s — retrying in %ds", url, wait)
            time.sleep(wait)
            continue

    raise RuntimeError(f"Failed to download {url} after {MAX_RETRIES} attempts")


def fetch_text(
    url: str,
    *,
    session: requests.Session | None = None,
) -> str:
    """Fetch a URL and return its text content, with retries and rate limiting."""
    sess = session or get_session()

    for attempt in range(1, MAX_RETRIES + 1):
        rate_limit()
        try:
            logger.debug("Fetching %s (attempt %d/%d)", url, attempt, MAX_RETRIES)
            resp = sess.get(url, timeout=60)
            resp.raise_for_status()
            return resp.text

        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 429 or (status is not None and status >= 500):
                wait = BACKOFF_FACTOR ** attempt
                logger.warning("HTTP %s for %s — retrying in %ds", status, url, wait)
                time.sleep(wait)
                continue
            logger.error("HTTP %s for %s — not retryable", status, url)
            raise

        except requests.ConnectionError:
            wait = BACKOFF_FACTOR ** attempt
            logger.warning("Connection error for %s — retrying in %ds", url, wait)
            time.sleep(wait)
            continue

    raise RuntimeError(f"Failed to fetch {url} after {MAX_RETRIES} attempts")
