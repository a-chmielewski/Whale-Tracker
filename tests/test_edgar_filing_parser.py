"""Tests for the Form 4 and 13D/13G filing parsers."""

from whale_tracker.transform.edgar_filing_parser import (
    parse_13d_13g,
    parse_ownership_xml,
)

SAMPLE_FORM4_XML = """\
<SEC-DOCUMENT>
<FILED>20250116
<ownershipDocument>
    <schemaVersion>X0407</schemaVersion>
    <documentType>4</documentType>
    <periodOfReport>2025-01-15</periodOfReport>
    <issuer>
        <issuerCik>0000012345</issuerCik>
        <issuerName>Acme Corp</issuerName>
        <issuerTradingSymbol>ACME</issuerTradingSymbol>
    </issuer>
    <reportingOwner>
        <reportingOwnerId>
            <rptOwnerCik>0000099999</rptOwnerCik>
            <rptOwnerName>Jane Smith</rptOwnerName>
        </reportingOwnerId>
        <reportingOwnerAddress>
            <rptOwnerStreet1>456 Oak Ave</rptOwnerStreet1>
            <rptOwnerStreet2></rptOwnerStreet2>
            <rptOwnerCity>Chicago</rptOwnerCity>
            <rptOwnerState>IL</rptOwnerState>
            <rptOwnerZipCode>60601</rptOwnerZipCode>
        </reportingOwnerAddress>
        <reportingOwnerRelationship>
            <isDirector>true</isDirector>
            <isOfficer>true</isOfficer>
            <isTenPercentOwner>false</isTenPercentOwner>
            <isOther>false</isOther>
            <officerTitle>CFO</officerTitle>
        </reportingOwnerRelationship>
    </reportingOwner>
    <nonDerivativeTable>
        <nonDerivativeTransaction>
            <securityTitle><value>Common Stock</value></securityTitle>
            <transactionDate><value>2025-01-14</value></transactionDate>
            <transactionCoding>
                <transactionCode>P</transactionCode>
                <equitySwapInvolved>0</equitySwapInvolved>
            </transactionCoding>
            <transactionAmounts>
                <transactionShares><value>5000</value></transactionShares>
                <transactionPricePerShare><value>32.10</value></transactionPricePerShare>
                <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
            </transactionAmounts>
            <postTransactionAmounts>
                <sharesOwnedFollowingTransaction><value>25000</value></sharesOwnedFollowingTransaction>
            </postTransactionAmounts>
            <ownershipNature>
                <directOrIndirectOwnership><value>D</value></directOrIndirectOwnership>
            </ownershipNature>
        </nonDerivativeTransaction>
    </nonDerivativeTable>
    <derivativeTable/>
</ownershipDocument>
</SEC-DOCUMENT>
"""


def test_parse_form4_submission() -> None:
    result = parse_ownership_xml(SAMPLE_FORM4_XML, "0001234567-25-000001")
    assert result is not None
    sub = result["submission"]
    assert sub["accession_number"] == "0001234567-25-000001"
    assert sub["form_type"] == "4"
    assert sub["issuer_cik"] == "0000012345"
    assert sub["issuer_name"] == "Acme Corp"
    assert sub["issuer_ticker"] == "ACME"
    assert sub["ingest_source"] == "EDGAR_DAILY"
    # filing_date must come from the SGML <FILED> header, not periodOfReport
    assert sub["filing_date"] == "2025-01-16"
    assert sub["period_of_report"] == "2025-01-15"
    assert sub["filing_date"] != sub["period_of_report"]


def test_parse_form4_filing_date_fallback() -> None:
    """When no <FILED> header is present, filing_date should be None (caller fills it in)."""
    result = parse_ownership_xml(
        SAMPLE_FORM4_XML.replace("<FILED>20250116\n", ""), "0001234567-25-000001"
    )
    assert result is not None
    assert result["submission"]["filing_date"] is None


def test_parse_form4_owner() -> None:
    result = parse_ownership_xml(SAMPLE_FORM4_XML, "0001234567-25-000001")
    assert result is not None
    owners = result["owners"]
    assert len(owners) == 1
    assert owners[0]["owner_cik"] == "0000099999"
    assert owners[0]["owner_name"] == "Jane Smith"
    assert owners[0]["is_director"] == 1
    assert owners[0]["officer_title"] == "CFO"


def test_parse_form4_transaction() -> None:
    result = parse_ownership_xml(SAMPLE_FORM4_XML, "0001234567-25-000001")
    assert result is not None
    txns = result["nonderiv_transactions"]
    assert len(txns) == 1
    assert txns[0]["transaction_code"] == "P"
    assert txns[0]["transaction_shares"] == 5000.0
    assert txns[0]["transaction_price"] == 32.10
    assert txns[0]["transaction_acquired_disposed"] == "A"
    assert txns[0]["shares_owned_after"] == 25000.0


def test_parse_form4_no_ownership_doc() -> None:
    result = parse_ownership_xml("<html>some garbage</html>", "bad-accession")
    assert result is None


# ── 13D/13G ──────────────────────────────────────────────────────────────

SAMPLE_13D_SGML = """\
<SEC-HEADER>
ACCESSION NUMBER: 0001234567-25-000099
<TYPE>SC 13D
<FILED>20250220
FILER:
    COMPANY DATA:
        <CONFORMED-NAME>Activist Fund LP
        <CIK>0000055555
SUBJECT COMPANY:
    COMPANY DATA:
        <CONFORMED-NAME>Target Corp
        <CIK>0000066666
</SEC-HEADER>
<DOCUMENT>
Percent of class: 7.5%
Aggregate amount beneficially owned: 15,000,000
</DOCUMENT>
"""


def test_parse_13d() -> None:
    result = parse_13d_13g(SAMPLE_13D_SGML, "0001234567-25-000099")
    assert result is not None
    assert result["form_type"] == "SC 13D"
    assert result["filer_cik"] == "0000055555"
    assert result["filer_name"] == "Activist Fund LP"
    assert result["issuer_cik"] == "0000066666"
    assert result["filing_date"] == "2025-02-20"
    assert result["percent_of_class"] == 7.5
    assert result["shares_beneficially_owned"] == 15000000.0


def test_parse_13d_no_form_type() -> None:
    result = parse_13d_13g("<html>random content</html>", "bad")
    assert result is None


SAMPLE_SCHEDULE_13D_SGML = """\
<SEC-DOCUMENT>0001731122-26-000291.txt : 20260224
<SEC-HEADER>0001731122-26-000291.hdr.sgml : 20260224
<ACCEPTANCE-DATETIME>20260224090458
ACCESSION NUMBER:		0001731122-26-000291
CONFORMED SUBMISSION TYPE:	SCHEDULE 13D
FILED AS OF DATE:		20260224

SUBJECT COMPANY:

	COMPANY DATA:
		COMPANY CONFORMED NAME:			NOODLES & Co
		CENTRAL INDEX KEY:			0001275158
		FISCAL YEAR END:			1229

	FILING VALUES:
		FORM TYPE:		SCHEDULE 13D

FILED BY:

	COMPANY DATA:
		COMPANY CONFORMED NAME:			Galloway Capital Partners, LLC
		CENTRAL INDEX KEY:			0001991451

	FILING VALUES:
		FORM TYPE:		SCHEDULE 13D

</SEC-HEADER>
<DOCUMENT>
<TYPE>SCHEDULE 13D
<SEQUENCE>1
<FILENAME>schedule13d.htm
<TEXT>
Percent of Class: 8.2%
Aggregate Amount Beneficially Owned: 5,000,000
</TEXT>
</DOCUMENT>
"""


def test_parse_schedule_13d_normalises_to_sc_form() -> None:
    """EDGAR daily index emits 'SCHEDULE 13D'; parser must normalise to 'SC 13D'."""
    result = parse_13d_13g(SAMPLE_SCHEDULE_13D_SGML, "0001731122-26-000291")
    assert result is not None
    assert result["form_type"] == "SC 13D"
    assert result["issuer_cik"] == "0001275158"
    assert result["issuer_name"] == "NOODLES & Co"
    assert result["filer_name"] == "Galloway Capital Partners, LLC"
    assert result["percent_of_class"] == 8.2
    assert result["shares_beneficially_owned"] == 5_000_000.0
