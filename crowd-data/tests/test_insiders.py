from crowd_data import insiders as INS

XML = """<ownershipDocument><aff10b5One>0</aff10b5One>
<reportingOwner><reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>CFO</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionDate><value>2026-12-01</value></transactionDate><transactionCoding><transactionCode>S</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>150.5</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>2026-12-02</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>200</value></transactionShares><transactionPricePerShare><value>149</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>2026-12-03</value></transactionDate><transactionCoding><transactionCode>A</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>500</value></transactionShares></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable><footnotes><footnote>Sold under a Rule 10b5-1 trading plan adopted in March.</footnote></footnotes></ownershipDocument>"""


def test_only_open_market_buys_and_sales_and_plan_sales_are_separated():
    rows = INS.parse_form4(XML, "0001-26-000001")
    assert [r["kind"] for r in rows] == ["plan_sale", "buy"]          # the award (code A) is not a market choice; the footnote marks the sale as planned
    assert rows[0]["value"] == 150500 and rows[0]["who"] == "Doe Jane" and rows[0]["title"] == "CFO"


def test_unplanned_sale_is_a_plain_sale():
    rows = INS.parse_form4(XML.replace("10b5-1", "ordinary"), "x")
    assert rows[0]["kind"] == "sale"
