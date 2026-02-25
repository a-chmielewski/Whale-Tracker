"""SEC and FINRA URL patterns and other constants."""

# ---------------------------------------------------------------------------
# SEC EDGAR — Quarterly bulk data sets
# ---------------------------------------------------------------------------

SEC_345_BASE_URL = (
    "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets"
)
SEC_345_ZIP_PATTERN = "{year}q{quarter}_form345.zip"

SEC_13F_BASE_URL = "https://www.sec.gov/files/structureddata/data/form-13f-data-sets"
SEC_13F_ZIP_PATTERN_LEGACY = "{year}q{quarter}_form13f.zip"

# Post-March-2024 naming uses date ranges, e.g. "01mar2025-31may2025_form13f.zip".
# Mapping from (year, quarter) → (start_date_str, end_date_str):
MONTH_RANGES_13F = {
    1: ("01dec{prev_year}", "28feb{year}"),
    2: ("01mar{year}", "31may{year}"),
    3: ("01jun{year}", "31aug{year}"),
    4: ("01sep{year}", "30nov{year}"),
}

# Year from which 13F switched to date-range naming (inclusive)
SEC_13F_DATE_RANGE_START_YEAR = 2024

# ---------------------------------------------------------------------------
# SEC EDGAR — Daily index (for Form 4, 13D, 13G)
# ---------------------------------------------------------------------------

EDGAR_DAILY_INDEX_BASE = "https://www.sec.gov/Archives/edgar/daily-index"
EDGAR_ARCHIVES_BASE = "https://www.sec.gov/Archives"

DAILY_FORM_TYPES_INSIDER = {"3", "3/A", "4", "4/A", "5", "5/A"}
DAILY_FORM_TYPES_BENEFICIAL = {
    "SC 13D",
    "SC 13D/A",
    "SC 13G",
    "SC 13G/A",
    # EDGAR daily index emits the full "SCHEDULE" spelling, not the "SC" abbreviation
    "SCHEDULE 13D",
    "SCHEDULE 13D/A",
    "SCHEDULE 13G",
    "SCHEDULE 13G/A",
}
DAILY_FORM_TYPES_ALL = DAILY_FORM_TYPES_INSIDER | DAILY_FORM_TYPES_BENEFICIAL

# ---------------------------------------------------------------------------
# Form 4 transaction codes
# ---------------------------------------------------------------------------

TRANSACTION_CODES = {
    "P": "Open-market purchase",
    "S": "Open-market sale",
    "A": "Grant/award",
    "D": "Disposition to issuer",
    "F": "Payment of exercise price or tax",
    "I": "Discretionary transaction",
    "M": "Exercise/conversion of derivative",
    "C": "Conversion of derivative",
    "E": "Expiration of short derivative",
    "G": "Gift",
    "L": "Small acquisition",
    "W": "Acquisition/disposition by will or succession",
    "Z": "Deposit/withdrawal from voting trust",
    "J": "Other",
    "K": "Equity swap or similar",
    "U": "Disposition due to tender of shares",
}

# ---------------------------------------------------------------------------
# FINRA
# ---------------------------------------------------------------------------

FINRA_QUERY_API_BASE = "https://api.finra.org/data/group/otcMarket"
FINRA_SHORT_INTEREST_DATASET = "consolidatedShortInterest"
FINRA_BLOCK_SUMMARY_DATASET = "weeklySummary"

# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

# Quarter boundaries for mapping dates to SEC quarterly index paths
QUARTER_MONTHS = {
    1: "QTR1",
    2: "QTR1",
    3: "QTR1",
    4: "QTR2",
    5: "QTR2",
    6: "QTR2",
    7: "QTR3",
    8: "QTR3",
    9: "QTR3",
    10: "QTR4",
    11: "QTR4",
    12: "QTR4",
}
