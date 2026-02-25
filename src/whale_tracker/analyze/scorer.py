"""Per-ticker composite bull signal scoring.

Merges the outputs of the five signal functions into a single ranked list.
Each signal contributes a fractional component (0.0–1.0) multiplied by its
weight to produce a final ``bull_score`` in the range 0–100.

Weights
-------
    Insider open-market buys (notional $) : 35
    Cluster insider buying                : 25
    New SC 13D / 13G filing               : 20
    Block trade volume surge              : 12
    Short-ratio drop (squeeze setup)      :  8
"""

import math
from typing import Any

# ---------------------------------------------------------------------------
# Normalisation constants
# ---------------------------------------------------------------------------

# Upper bound for the insider notional log-scale.  $100 M → score 1.0.
_MAX_NOTIONAL_LOG: float = math.log10(100_000_000)

# Block-surge denominator: a 10x surge → score 1.0; 1.5x → ~0.
_BLOCK_SURGE_DENOM: float = 8.5  # (10.0 - 1.5)

# Short-ratio drop denominator: a 10-percentage-point drop → score 1.0.
_SHORT_DROP_DENOM: float = 0.10

# Weights must sum to 100.
_WEIGHTS: dict[str, int] = {
    "insider": 35,
    "cluster": 25,
    "stake":   20,
    "block":   12,
    "short":    8,
}

assert sum(_WEIGHTS.values()) == 100, "Signal weights must sum to 100"


# ---------------------------------------------------------------------------
# Component scorers  (each returns 0.0 – 1.0)
# ---------------------------------------------------------------------------

def _score_insider(notional_value: float) -> float:
    """Log-scaled fraction of the $100 M upper bound."""
    if notional_value <= 0:
        return 0.0
    return min(math.log10(notional_value) / _MAX_NOTIONAL_LOG, 1.0)


def _score_cluster(cluster_size: int) -> float:
    """Fractional score based on number of distinct insiders buying together.

    1 insider → 0.0 (no cluster),  2 → 0.40,  3 → 0.67,  4+ → 1.0.
    """
    if cluster_size < 2:
        return 0.0
    return min((cluster_size - 1) / 3.0, 1.0)


def _score_stake(form_type: str | None) -> float:
    """1.0 for SC 13D (activist), 0.5 for SC 13G (passive), 0.0 if absent."""
    if not form_type:
        return 0.0
    if "13D" in form_type:
        return 1.0
    return 0.5


def _score_block(surge_ratio: float | None) -> float:
    """Linear ramp from 1.5x (≈ 0.0) to 10x (1.0)."""
    if surge_ratio is None or surge_ratio < 1.5:
        return 0.0
    return min((surge_ratio - 1.5) / _BLOCK_SURGE_DENOM, 1.0)


def _score_short(ratio_delta: float | None) -> float:
    """Converts a negative delta (dropping short ratio) to a 0.0–1.0 score.

    A 10 percentage-point drop → 1.0.  Positive deltas (worsening) → 0.0.
    """
    if ratio_delta is None or ratio_delta >= 0:
        return 0.0
    return min(-ratio_delta / _SHORT_DROP_DENOM, 1.0)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_scores(
    buys: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    stakes: list[dict[str, Any]],
    surges: list[dict[str, Any]],
    shorts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge all signals per ticker and return a scored, sorted list.

    Parameters
    ----------
    buys:     output of ``signals.insider_buys``
    clusters: output of ``signals.cluster_buys``
    stakes:   output of ``signals.new_large_stakes``
    surges:   output of ``signals.block_surge``
    shorts:   output of ``signals.short_momentum``

    Returns
    -------
    List of dicts (one per ticker) containing ``bull_score`` plus all raw
    signal fields used by the formatter, sorted by ``bull_score`` descending.

    Each output dict keys
    ---------------------
    ticker, company, bull_score,
    insider_notional, insider_count, cluster_size,
    has_13d, has_13g, stake_form, stake_filer, stake_pct,
    block_surge_ratio,
    short_ratio, short_ratio_delta
    """
    # Index by ticker, keeping the first (highest-ranked) row per ticker.
    # For buys/clusters/surges/shorts there is at most one row per ticker;
    # for stakes there may be several — prefer SC 13D over SC 13G.
    buy_map: dict[str, dict] = {r["ticker"]: r for r in reversed(buys)}
    cluster_map: dict[str, dict] = {r["ticker"]: r for r in reversed(clusters)}
    surge_map: dict[str, dict] = {r["ticker"]: r for r in reversed(surges)}
    short_map: dict[str, dict] = {r["ticker"]: r for r in reversed(shorts)}

    stake_map: dict[str, dict] = {}
    for row in stakes:
        ticker = row["ticker"]
        existing = stake_map.get(ticker)
        if existing is None or (
            "13D" in row.get("form_type", "")
            and "13D" not in existing.get("form_type", "")
        ):
            stake_map[ticker] = row

    all_tickers: set[str] = (
        set(buy_map) | set(cluster_map) | set(stake_map) | set(surge_map) | set(short_map)
    )

    results: list[dict[str, Any]] = []

    for ticker in all_tickers:
        buy_row     = buy_map.get(ticker)
        cluster_row = cluster_map.get(ticker)
        stake_row   = stake_map.get(ticker)
        surge_row   = surge_map.get(ticker)
        short_row   = short_map.get(ticker)

        company = (
            (buy_row or cluster_row or stake_row or {}).get("company")
            or ticker
        )

        notional      = float(buy_row["notional_value"])   if buy_row     else 0.0
        insider_count = int(buy_row["insider_count"])      if buy_row     else 0
        # Use the more granular cluster_size when available.
        cluster_size  = (
            int(cluster_row["max_cluster_size"]) if cluster_row else insider_count
        )
        stake_form    = stake_row["form_type"]    if stake_row  else None
        surge_ratio   = float(surge_row["surge_ratio"])  if surge_row  else None
        ratio_delta   = float(short_row["ratio_delta"])  if short_row  else None

        bull_score = round(
            _score_insider(notional)      * _WEIGHTS["insider"]
            + _score_cluster(cluster_size) * _WEIGHTS["cluster"]
            + _score_stake(stake_form)     * _WEIGHTS["stake"]
            + _score_block(surge_ratio)    * _WEIGHTS["block"]
            + _score_short(ratio_delta)    * _WEIGHTS["short"],
            1,
        )

        results.append(
            {
                "ticker":            ticker,
                "company":           company,
                "bull_score":        bull_score,
                "insider_notional":  notional,
                "insider_count":     insider_count,
                "cluster_size":      cluster_size,
                "has_13d":           bool(stake_form and "13D" in stake_form),
                "has_13g":           bool(
                    stake_form
                    and "13G" in stake_form
                    and "13D" not in stake_form
                ),
                "stake_form":        stake_form,
                "stake_filer":       stake_row["filer_name"]      if stake_row else None,
                "stake_pct":         stake_row["percent_of_class"] if stake_row else None,
                "block_surge_ratio": surge_ratio,
                "short_ratio":       float(short_row["short_ratio"]) if short_row else None,
                "short_ratio_delta": ratio_delta,
            }
        )

    results.sort(key=lambda r: r["bull_score"], reverse=True)
    return results
