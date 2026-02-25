"""Tests for FINRA transform/validation."""

from whale_tracker.transform.finra import (
    validate_block_summary,
    validate_short_interest,
)


def test_validate_short_interest_filters_empty_symbol() -> None:
    rows = [
        {
            "symbol": "AAPL",
            "total_volume": 1000,
            "short_volume": 500,
            "short_exempt_volume": 0,
        },
        {
            "symbol": "",
            "total_volume": 100,
            "short_volume": 50,
            "short_exempt_volume": 0,
        },
        {
            "symbol": None,
            "total_volume": 200,
            "short_volume": 100,
            "short_exempt_volume": 0,
        },
    ]
    valid = validate_short_interest(rows)
    assert len(valid) == 1
    assert valid[0]["symbol"] == "AAPL"


def test_validate_short_interest_filters_negative_volume() -> None:
    rows = [
        {
            "symbol": "TSLA",
            "total_volume": -100,
            "short_volume": 50,
            "short_exempt_volume": 0,
        },
    ]
    valid = validate_short_interest(rows)
    assert len(valid) == 0


def test_validate_block_summary_filters_empty_symbol() -> None:
    rows = [
        {
            "symbol": "MSFT",
            "total_trades": 10,
            "total_shares": 5000,
            "total_notional": 125000,
        },
        {"symbol": "", "total_trades": 1, "total_shares": 100, "total_notional": 2500},
    ]
    valid = validate_block_summary(rows)
    assert len(valid) == 1
    assert valid[0]["symbol"] == "MSFT"
