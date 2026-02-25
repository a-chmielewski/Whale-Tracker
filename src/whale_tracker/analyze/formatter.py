"""Console table and JSON file output for the daily bull signal report."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from whale_tracker.config import PROJECT_ROOT

# ---------------------------------------------------------------------------
# Value formatters
# ---------------------------------------------------------------------------

def _fmt_dollars(value: float | None) -> str:
    if not value:
        return "—"
    if value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.1f}B"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"${value / 1_000:.0f}K"
    return f"${value:.0f}"


def _fmt_ratio(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f}x"


def _fmt_pct_delta(value: float | None) -> str:
    if value is None:
        return "—"
    pct = value * 100
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.1f}%"


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f}%"


def _stake_label(row: dict[str, Any]) -> str:
    if row.get("has_13d"):
        return "13D"
    if row.get("has_13g"):
        return "13G"
    return "—"


# ---------------------------------------------------------------------------
# Console output
# ---------------------------------------------------------------------------

_COL_WIDTHS = {
    "rank":     4,
    "ticker":   8,
    "score":    5,
    "insider":  10,
    "insiders": 8,
    "stake":    5,
    "block":    6,
    "short":    8,
}

_HEADER = (
    f"{'Rank':>{_COL_WIDTHS['rank']}}  "
    f"{'Ticker':<{_COL_WIDTHS['ticker']}}  "
    f"{'Score':>{_COL_WIDTHS['score']}}  "
    f"{'Insider $':>{_COL_WIDTHS['insider']}}  "
    f"{'Insiders':>{_COL_WIDTHS['insiders']}}  "
    f"{'Stake':>{_COL_WIDTHS['stake']}}  "
    f"{'Block':>{_COL_WIDTHS['block']}}  "
    f"{'Short Δ':>{_COL_WIDTHS['short']}}  "
    f"Company"
)

_SEPARATOR = "─" * len(_HEADER)


def print_report(
    rows: list[dict[str, Any]],
    report_date: str,
    top: int = 20,
) -> None:
    """Print a fixed-width ranked table to stdout.

    Columns
    -------
    Rank   : overall rank by bull_score
    Ticker : stock ticker symbol
    Score  : composite bull_score (0–100)
    Insider $ : total notional value of insider open-market purchases
    Insiders  : number of distinct insiders who purchased
    Stake  : SC 13D (activist) or SC 13G (passive) flag
    Block  : block-trade notional surge ratio vs 20-day average
    Short Δ : day-over-day change in short-sale volume ratio
    Company : issuer name (truncated to 40 chars)
    """
    visible = rows[:top]

    print()
    print("=" * 62)
    print(f"  Whale Tracker — Bull Signal Report  {report_date}")
    print("=" * 62)
    print()
    print(_HEADER)
    print(_SEPARATOR)

    for rank, row in enumerate(visible, start=1):
        print(
            f"{rank:>{_COL_WIDTHS['rank']}}  "
            f"{row['ticker']:<{_COL_WIDTHS['ticker']}}  "
            f"{row['bull_score']:>{_COL_WIDTHS['score']}.1f}  "
            f"{_fmt_dollars(row.get('insider_notional')):>{_COL_WIDTHS['insider']}}  "
            f"{row.get('insider_count', 0):>{_COL_WIDTHS['insiders']}}  "
            f"{_stake_label(row):>{_COL_WIDTHS['stake']}}  "
            f"{_fmt_ratio(row.get('block_surge_ratio')):>{_COL_WIDTHS['block']}}  "
            f"{_fmt_pct_delta(row.get('short_ratio_delta')):>{_COL_WIDTHS['short']}}  "
            f"{(row.get('company') or '')[:40]}"
        )

    print()
    print(f"  {len(visible)} ticker(s) shown.  Scores are 0–100 composite bull signals.")
    print()
    _print_legend()


def _print_legend() -> None:
    print(
        "  Legend:\n"
        "    Score     weighted composite (insider 35 | cluster 25 | stake 20 |\n"
        "                                  block 12 | short-drop 8)\n"
        "    Insider $ total notional of open-market insider purchases\n"
        "    Insiders  distinct insiders who purchased in lookback window\n"
        "    Stake     SC 13D = activist 5%+ filing; SC 13G = passive 5%+ filing\n"
        "    Block     block-trade notional vs 20-day trailing average\n"
        "    Short Δ   day-over-day change in short-vol / total-vol ratio\n"
    )


# ---------------------------------------------------------------------------
# JSON export
# ---------------------------------------------------------------------------

def save_json(
    rows: list[dict[str, Any]],
    report_date: str,
    top: int = 20,
) -> Path:
    """Write the top-*top* rows to ``data/reports/<report_date>.json``.

    Returns the absolute path of the written file.
    """
    reports_dir = PROJECT_ROOT / "data" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    output_path = reports_dir / f"{report_date}.json"

    payload: dict[str, Any] = {
        "report_date":  report_date,
        "generated_at": date.today().isoformat(),
        "top":          top,
        "score_weights": {
            "insider_notional": 35,
            "cluster_buying":   25,
            "large_stake_13d":  20,
            "block_surge":      12,
            "short_drop":        8,
        },
        "results": rows[:top],
    }

    output_path.write_text(
        json.dumps(payload, indent=2, default=str),
        encoding="utf-8",
    )
    return output_path
