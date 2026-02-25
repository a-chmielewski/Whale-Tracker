"""CLI entrypoint for the Whale Tracker ETL pipeline.

Usage examples:
    python -m whale_tracker.cli init-db
    python -m whale_tracker.cli quarterly --source 345 --quarter 2025-Q4
    python -m whale_tracker.cli quarterly --source all --quarters 2024-Q1 2025-Q4
    python -m whale_tracker.cli daily --date 2025-02-24
    python -m whale_tracker.cli daily  # defaults to yesterday
    python -m whale_tracker.cli report
    python -m whale_tracker.cli report --date 2025-02-24 --lookback 7 --top 20
    python -m whale_tracker.cli report --output json
"""

import argparse
import logging
import sys
from datetime import date, timedelta

from whale_tracker.config import LOG_LEVEL

logger = logging.getLogger("whale_tracker")


def _setup_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _parse_quarter(label: str) -> tuple[int, int]:
    """Parse '2025-Q4' or '2025Q4' into (2025, 4)."""
    label = label.upper().replace("-", "")
    if "Q" not in label:
        raise argparse.ArgumentTypeError(f"Invalid quarter format: {label!r}")
    year_str, q_str = label.split("Q")
    return int(year_str), int(q_str)


# ── quarterly ────────────────────────────────────────────────────────────


def _run_quarterly_345(year: int, quarter: int, *, force: bool = False) -> int:
    from whale_tracker.extract.sec_345 import download_345
    from whale_tracker.load.writer import record_etl_run, write_insider_data
    from whale_tracker.transform.sec_345 import parse_345_zip

    label = f"{year}-Q{quarter}"
    logger.info("=== Quarterly 345: %s ===", label)

    zip_path = download_345(year, quarter, force=force)
    data = parse_345_zip(zip_path)
    counts = write_insider_data(
        data.submissions,
        data.reporting_owners,
        data.nonderiv_transactions,
        data.nonderiv_holdings,
        data.deriv_transactions,
        data.deriv_holdings,
    )
    total = sum(counts.values())
    record_etl_run("quarterly", "345", label, "completed", total)
    logger.info("345 %s complete — %d total rows", label, total)
    return total


def _run_quarterly_13f(year: int, quarter: int, *, force: bool = False) -> int:
    from whale_tracker.extract.sec_13f import download_13f
    from whale_tracker.load.writer import record_etl_run, write_institutional_data
    from whale_tracker.transform.sec_13f import parse_13f_zip

    label = f"{year}-Q{quarter}"
    logger.info("=== Quarterly 13F: %s ===", label)

    zip_path = download_13f(year, quarter, force=force)
    data = parse_13f_zip(zip_path)
    counts = write_institutional_data(data.filings, data.holdings)
    total = sum(counts.values())
    record_etl_run("quarterly", "13f", label, "completed", total)
    logger.info("13F %s complete — %d total rows", label, total)
    return total


def cmd_quarterly(args: argparse.Namespace) -> None:
    from whale_tracker.load.writer import init_db

    init_db()

    quarters: list[tuple[int, int]] = []
    if args.quarter:
        quarters.append(_parse_quarter(args.quarter))
    elif args.quarters:
        start = _parse_quarter(args.quarters[0])
        end = _parse_quarter(args.quarters[1])
        y, q = start
        while (y, q) <= end:
            quarters.append((y, q))
            q += 1
            if q > 4:
                q = 1
                y += 1
    else:
        logger.error("Specify --quarter or --quarters")
        sys.exit(1)

    source = args.source.lower()
    for year, qtr in quarters:
        try:
            if source in ("345", "all"):
                _run_quarterly_345(year, qtr, force=args.force)
        except Exception:
            logger.exception("Failed quarterly 345 for %dQ%d", year, qtr)

        try:
            if source in ("13f", "all"):
                _run_quarterly_13f(year, qtr, force=args.force)
        except Exception:
            logger.exception("Failed quarterly 13F for %dQ%d", year, qtr)


# ── daily ────────────────────────────────────────────────────────────────


def _run_daily_edgar(d: date) -> int:
    from whale_tracker.constants import (
        DAILY_FORM_TYPES_BENEFICIAL,
        DAILY_FORM_TYPES_INSIDER,
    )
    from whale_tracker.extract.edgar_daily import (
        fetch_daily_index,
        fetch_filing_content,
    )
    from whale_tracker.load.writer import (
        get_known_accessions,
        record_etl_run,
        write_beneficial_ownership,
        write_insider_data,
    )
    from whale_tracker.transform.edgar_filing_parser import (
        parse_13d_13g,
        parse_ownership_xml,
    )

    PROGRESS_INTERVAL = 100

    logger.info("=== Daily EDGAR: %s ===", d)
    filings = fetch_daily_index(d)
    total = len(filings)

    all_accessions = {f.filename.split("/")[-1].replace(".txt", "") for f in filings}
    known_accessions = get_known_accessions(all_accessions)
    new_count = len(all_accessions) - len(known_accessions)
    logger.info(
        "Daily EDGAR %s: %d filings to fetch, %d already in DB (skipping)",
        d,
        new_count,
        total - new_count,
    )

    insider_subs = []
    insider_owners = []
    insider_nd_trans = []
    insider_nd_hold = []
    insider_d_trans = []
    insider_d_hold = []
    bo_filings = []

    skipped = 0
    fetched = 0

    for i, filing in enumerate(filings, start=1):
        accession = filing.filename.split("/")[-1].replace(".txt", "")

        if accession in known_accessions:
            skipped += 1
        else:
            try:
                raw = fetch_filing_content(filing)
            except Exception:
                logger.warning(
                    "Failed to fetch %s — skipping", filing.filing_url, exc_info=True
                )
            else:
                fetched += 1
                if filing.form_type in DAILY_FORM_TYPES_INSIDER:
                    parsed = parse_ownership_xml(raw, accession)
                    if parsed is not None:
                        # Override filing_date from the index if parser couldn't determine it
                        if not parsed["submission"].get("filing_date"):
                            parsed["submission"]["filing_date"] = filing.date_filed
                        if not parsed["submission"].get("form_type"):
                            parsed["submission"]["form_type"] = filing.form_type
                        insider_subs.append(parsed["submission"])
                        insider_owners.extend(parsed["owners"])
                        insider_nd_trans.extend(parsed["nonderiv_transactions"])
                        insider_nd_hold.extend(parsed["nonderiv_holdings"])
                        insider_d_trans.extend(parsed["deriv_transactions"])
                        insider_d_hold.extend(parsed["deriv_holdings"])

                elif filing.form_type in DAILY_FORM_TYPES_BENEFICIAL:
                    parsed = parse_13d_13g(raw, accession)
                    if parsed is not None:
                        if not parsed.get("filing_date"):
                            parsed["filing_date"] = filing.date_filed
                        bo_filings.append(parsed)

        if i % PROGRESS_INTERVAL == 0:
            logger.info(
                "Progress: %d/%d filings processed (%d fetched, %d skipped)",
                i,
                total,
                fetched,
                skipped,
            )

    total = 0
    if insider_subs:
        counts = write_insider_data(
            insider_subs,
            insider_owners,
            insider_nd_trans,
            insider_nd_hold,
            insider_d_trans,
            insider_d_hold,
        )
        total += sum(counts.values())

    if bo_filings:
        counts = write_beneficial_ownership(bo_filings)
        total += sum(counts.values())

    record_etl_run("daily", "edgar_daily", d.isoformat(), "completed", total)
    logger.info("Daily EDGAR %s complete — %d total rows", d, total)
    return total


def _run_daily_finra(d: date) -> int:
    from whale_tracker.extract.finra import fetch_block_summary, fetch_short_sale_volume
    from whale_tracker.load.writer import (
        record_etl_run,
        write_finra_block_summary,
        write_finra_short_interest,
    )
    from whale_tracker.transform.finra import (
        validate_block_summary,
        validate_short_interest,
    )

    logger.info("=== Daily FINRA: %s ===", d)
    total = 0

    try:
        short_rows = fetch_short_sale_volume(d)
        short_rows = validate_short_interest(short_rows)
        total += write_finra_short_interest(short_rows)
    except Exception:
        logger.exception("Failed FINRA short interest for %s", d)

    try:
        block_rows = fetch_block_summary(d)
        block_rows = validate_block_summary(block_rows)
        total += write_finra_block_summary(block_rows)
    except Exception:
        logger.exception("Failed FINRA block summary for %s", d)

    record_etl_run("daily", "finra", d.isoformat(), "completed", total)
    logger.info("Daily FINRA %s complete — %d total rows", d, total)
    return total


def cmd_daily(args: argparse.Namespace) -> None:
    from whale_tracker.load.writer import init_db

    init_db()

    if args.date:
        d = date.fromisoformat(args.date)
    else:
        d = date.today() - timedelta(days=1)

    sources = set(args.sources.split(",")) if args.sources else {"edgar", "finra"}

    if "edgar" in sources:
        try:
            _run_daily_edgar(d)
        except Exception:
            logger.exception("Daily EDGAR failed for %s", d)

    if "finra" in sources:
        try:
            _run_daily_finra(d)
        except Exception:
            logger.exception("Daily FINRA failed for %s", d)


# ── report ───────────────────────────────────────────────────────────────


def cmd_report(args: argparse.Namespace) -> None:
    import sqlite3

    from whale_tracker.analyze.formatter import print_report, save_json
    from whale_tracker.analyze.scorer import compute_scores
    from whale_tracker.analyze.signals import (
        block_surge,
        cluster_buys,
        insider_buys,
        new_large_stakes,
        short_momentum,
    )
    from whale_tracker.config import get_db_path

    if args.date:
        report_date = args.date
    else:
        report_date = (date.today() - timedelta(days=1)).isoformat()

    lookback: int = args.lookback
    top: int = args.top

    db_path = get_db_path()
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")

    try:
        buys     = insider_buys(conn, report_date, lookback)
        clusters = cluster_buys(conn, report_date, lookback)
        stakes   = new_large_stakes(conn, report_date, lookback)
        surges   = block_surge(conn, report_date)
        shorts   = short_momentum(conn, report_date)
    finally:
        conn.close()

    scored = compute_scores(buys, clusters, stakes, surges, shorts)

    if args.output == "json":
        output_path = save_json(scored, report_date, top)
        logger.info("Report saved to %s", output_path)
        print(f"Report saved to {output_path}")
    else:
        print_report(scored, report_date, top)


# ── init-db ──────────────────────────────────────────────────────────────


def cmd_init_db(args: argparse.Namespace) -> None:
    from whale_tracker.load.writer import init_db

    init_db()


# ── main ─────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="whale-tracker",
        description="Whale Tracker ETL — SEC insider/institutional filings + FINRA data",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init-db
    sub.add_parser("init-db", help="Create database tables from schema.sql")

    # quarterly
    q = sub.add_parser("quarterly", help="Run quarterly bulk ETL")
    q.add_argument("--source", required=True, choices=["345", "13f", "all"])
    q.add_argument("--quarter", help="Single quarter, e.g. 2025-Q4")
    q.add_argument(
        "--quarters",
        nargs=2,
        metavar=("START", "END"),
        help="Quarter range, e.g. 2024-Q1 2025-Q4",
    )
    q.add_argument("--force", action="store_true", help="Re-download even if cached")

    # daily
    d = sub.add_parser("daily", help="Run daily update ETL")
    d.add_argument("--date", help="Date in YYYY-MM-DD (default: yesterday)")
    d.add_argument("--sources", help="Comma-separated: edgar,finra (default: both)")

    # report
    r = sub.add_parser(
        "report",
        help="Generate daily bull signal report from the database",
    )
    r.add_argument(
        "--date",
        help="Report date in YYYY-MM-DD (default: yesterday)",
    )
    r.add_argument(
        "--lookback",
        type=int,
        default=7,
        metavar="DAYS",
        help="Days to look back for insider/stake signals (default: 7)",
    )
    r.add_argument(
        "--top",
        type=int,
        default=20,
        metavar="N",
        help="Number of top tickers to display (default: 20)",
    )
    r.add_argument(
        "--output",
        choices=["console", "json"],
        default="console",
        help="Output format: console table (default) or JSON file",
    )

    return parser


def main() -> None:
    _setup_logging()
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "init-db":   cmd_init_db,
        "quarterly": cmd_quarterly,
        "daily":     cmd_daily,
        "report":    cmd_report,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
