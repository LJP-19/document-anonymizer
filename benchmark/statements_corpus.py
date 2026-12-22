"""Second synthetic corpus: the OTHER documents in a high-earner's tax file.

`forms_corpus.py` covers the return itself. A preparer also receives, and must
share anonymized, the source documents behind it: a brokerage 1099 composite,
a bank statement, an equity-award (RSU) statement, an engagement letter and an
e-file authorization. Their layouts differ from a government form - captions
end with a colon on the same line, values sit in a right-hand column, names
appear in prose and salutations, account numbers are partly masked - and each
mixes identity with figures that must be preserved.

Every value is invented. Geometry is recorded per item, so scoring is by
position (see run_forms_benchmark.geometric_labeller), not by guessing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .forms_corpus import BLACK, FormDoc, Item

GREY = (0.25, 0.25, 0.3)


def _kv(d: FormDoc, page: int, x: float, y: float, caption: str, value: str, category: str,
        *, pii: bool = True, gap: float = 110, size: float = 9.0) -> None:
    """'Caption:' then the value further right on the same row (statement style)."""
    d.text(page, x, y, caption, size=size, color=GREY, category="form_text")
    d.text(page, x + gap, y, value, size=size, color=BLACK, pii=pii, category=category)


def _prose(d: FormDoc, page: int, x: float, y: float, parts: list[tuple[str, bool, str]],
           size: float = 10.0) -> None:
    """A sentence whose identity parts are recorded as PII items."""
    import pymupdf

    for text, is_pii, cat in parts:
        if x > 54 and not text.startswith((",", ".", ":")):
            x += pymupdf.get_text_length(" ", fontname="helv", fontsize=size)
        d.text(page, x, y, text, size=size, color=BLACK, pii=is_pii,
               category=cat if is_pii else "software_text")
        x += pymupdf.get_text_length(text, fontname="helv", fontsize=size)


def build_brokerage_1099(path: Path) -> FormDoc:
    d = FormDoc("brokerage_1099")
    p = d.page()
    d.text(p, 54, 50, "Summit Ridge Securities", size=14, color=BLACK, category="software_text")
    d.text(p, 54, 66, "2025 Consolidated Form 1099", size=11, color=BLACK, category="software_text")
    d.text(p, 54, 96, "Recipient", size=8, color=GREY)
    d.value(p, 54, 110, "ODALYS P. VERHOEVEN", "person", size=9)
    d.value(p, 54, 122, "2217 BRAMBLEWOOD TER APT 4C", "address", size=9)
    d.value(p, 54, 134, "LAKE OSWEGO OR 97035-1182", "address", size=9)
    _kv(d, p, 340, 96, "Account Number:", "7741-20093", "id")
    _kv(d, p, 340, 110, "Recipient's TIN:", "***-**-6619", "ssn")
    # A payer's TIN is treated as identity like the payer's name (owner, 0.42.5).
    _kv(d, p, 340, 124, "Payer's TIN:", "13-4410987", "ein")
    _kv(d, p, 340, 138, "Document ID:", "SR25-118340", "software_value", pii=False)
    d.text(p, 54, 170, "Form 1099-DIV  Dividends and Distributions", size=10, color=BLACK, category="form_text")
    rows = [("1a Total ordinary dividends", "$18,442.17"), ("1b Qualified dividends", "$15,903.40"),
            ("2a Total capital gain distr.", "$6,118.00"), ("7 Foreign tax paid", "$412.55")]
    for i, (cap, amt) in enumerate(rows):
        d.text(p, 54, 188 + 14 * i, cap, size=9, color=GREY)
        d.text(p, 400, 188 + 14 * i, amt, size=9, color=BLACK, category="money")
    d.text(p, 54, 260, "Form 1099-INT  Interest Income", size=10, color=BLACK, category="form_text")
    d.text(p, 54, 278, "1 Interest income", size=9, color=GREY)
    d.text(p, 400, 278, "$2,081.93", size=9, color=BLACK, category="money")
    d.text(p, 54, 310, "Questions? Call Client Services at 1-800-555-0142, Monday through Friday.",
           size=8, color=GREY, category="software_text")
    # page 2: transactions, with the recipient's name in the running header
    p = d.page()
    d.text(p, 54, 40, "Summit Ridge Securities", size=9, color=GREY, category="software_text")
    d.value(p, 380, 40, "ODALYS P. VERHOEVEN", "person", size=9)
    d.text(p, 54, 52, "Account", size=9, color=GREY, category="form_text")
    d.text(p, 90, 52, "7741-20093", size=9, color=GREY, pii=True, category="id")
    d.text(p, 54, 80, "Proceeds from Broker Transactions (Form 1099-B)", size=10, color=BLACK, category="form_text")
    hdr = ["Description", "Date acquired", "Date sold", "Proceeds", "Cost basis"]
    xs = [54, 220, 300, 380, 470]
    for x, h in zip(xs, hdr):
        d.text(p, x, 100, h, size=8, color=GREY)
    trades = [("APPLE INC", "03/14/2022", "05/02/2025", "$12,410.00", "$9,880.12"),
              ("VANGUARD TOTAL STK MKT", "11/01/2020", "07/18/2025", "$30,002.55", "$21,415.00"),
              ("MICROSOFT CORP", "02/09/2023", "09/30/2025", "$8,773.10", "$6,120.40")]
    for r, row in enumerate(trades):
        y = 116 + 14 * r
        d.text(p, xs[0], y, row[0], size=9, color=BLACK, category="software_text")
        for x, v in zip(xs[1:3], row[1:3]):
            d.text(p, x, y, v, size=9, color=BLACK, category="software_text")
        for x, v in zip(xs[3:], row[3:]):
            d.text(p, x, y, v, size=9, color=BLACK, category="money")
    return d


def build_bank_statement(path: Path) -> FormDoc:
    d = FormDoc("bank_statement")
    p = d.page()
    d.text(p, 54, 50, "Harborline Federal Credit Union", size=14, color=BLACK, category="software_text")
    d.text(p, 54, 64, "PO Box 7700, Portland OR 97208", size=8, color=GREY, category="software_text")
    d.value(p, 54, 100, "Tobias R. Achterberg", "person", size=10)
    d.value(p, 54, 113, "Imani Achterberg", "person", size=10)
    d.value(p, 54, 126, "88 Quillfeather Lane", "address", size=10)
    d.value(p, 54, 139, "Beaverton, OR 97006", "address", size=10)
    _kv(d, p, 340, 100, "Statement period:", "12/01/2025 - 12/31/2025", "software_value", pii=False)
    _kv(d, p, 340, 114, "Member number:", "0045529817", "id")
    _kv(d, p, 340, 128, "Checking account:", "xxxxxx3307", "id")
    _kv(d, p, 340, 142, "Phone:", "(503) 555-0188", "phone")
    d.text(p, 54, 180, "Account Summary", size=11, color=BLACK, category="form_text")
    summary = [("Beginning balance", "$24,118.40"), ("Deposits and credits", "$31,906.12"),
               ("Withdrawals and debits", "$28,447.09"), ("Ending balance", "$27,577.43")]
    for i, (cap, amt) in enumerate(summary):
        d.text(p, 54, 198 + 14 * i, cap, size=9, color=GREY)
        d.text(p, 400, 198 + 14 * i, amt, size=9, color=BLACK, category="money")
    d.text(p, 54, 270, "Transactions", size=11, color=BLACK, category="form_text")
    tx = [("12/02", "PAYROLL DEPOSIT NORTHGATE SYSTEMS", "$15,953.06"),
          ("12/05", "ONLINE TRANSFER TO SAVINGS", "$2,000.00"),
          ("12/09", "MORTGAGE PAYMENT", "$4,812.33"),
          ("12/15", "CHECK 1043", "$640.00"),
          ("12/16", "PAYROLL DEPOSIT NORTHGATE SYSTEMS", "$15,953.06"),
          ("12/22", "COSTCO WHSE #0112", "$311.87")]
    for r, (dt, desc, amt) in enumerate(tx):
        y = 288 + 13 * r
        d.text(p, 54, y, dt, size=9, color=BLACK, category="software_text")
        d.text(p, 100, y, desc, size=9, color=BLACK, category="software_text")
        d.text(p, 430, y, amt, size=9, color=BLACK, category="money")
    d.text(p, 54, 380, "Dividends earned this period: $4.12. Annual percentage yield earned 0.15%.",
           size=8, color=GREY, category="software_text")
    return d


def build_rsu_statement(path: Path) -> FormDoc:
    d = FormDoc("rsu_statement")
    p = d.page()
    d.text(p, 54, 50, "Equity Award Release Confirmation", size=13, color=BLACK, category="software_text")
    _kv(d, p, 54, 84, "Participant:", "Kenji Wakabayashi-Ruiz", "person")
    _kv(d, p, 54, 98, "Employee ID:", "E0093317", "id")
    _kv(d, p, 54, 112, "Email:", "kenji.wr@fernmail.example", "email")
    _kv(d, p, 54, 126, "Company:", "Northgate Systems, Inc.", "employer")
    _kv(d, p, 320, 84, "Grant number:", "RSU-2022-04471", "software_value", pii=False)
    _kv(d, p, 320, 98, "Release date:", "08/15/2025", "software_value", pii=False)
    _kv(d, p, 320, 112, "Shares released:", "212", "money", pii=False)
    _kv(d, p, 320, 126, "Market value per share:", "$187.42", "money", pii=False)
    d.text(p, 54, 170, "Tax Withholding", size=11, color=BLACK, category="form_text")
    wh = [("Federal income tax (22%)", "$8,741.27"), ("State income tax", "$3,977.90"),
          ("Social Security", "$2,463.55"), ("Medicare", "$576.15"), ("Net shares deposited", "131")]
    for i, (cap, amt) in enumerate(wh):
        d.text(p, 54, 188 + 14 * i, cap, size=9, color=GREY)
        d.text(p, 400, 188 + 14 * i, amt, size=9, color=BLACK, category="money")
    d.text(p, 54, 280, "Shares were deposited to brokerage account ending 5521.", size=9,
           color=BLACK, category="software_text")
    return d


def build_engagement_letter(path: Path) -> FormDoc:
    d = FormDoc("engagement_letter")
    p = d.page()
    d.text(p, 54, 50, "Larkspur Tax Advisory LLP", size=13, color=BLACK, category="software_text")
    d.text(p, 54, 64, "Certified Public Accountants", size=9, color=GREY, category="software_text")
    d.text(p, 54, 100, "January 12, 2026", size=10, color=BLACK, category="software_text")
    _prose(d, p, 54, 124, [("Dr.", False, ""), ("Priyanka Selvaraj-Hoang", True, "person")])
    _prose(d, p, 54, 137, [("and Mr.", False, ""), ("Anselm Hoang", True, "person")])
    d.value(p, 54, 150, "1450 Copperleaf Drive", "address", size=10)
    d.value(p, 54, 163, "Cupertino, CA 95014", "address", size=10)
    _prose(d, p, 54, 196, [("Dear", False, ""), ("Priyanka", True, "person"), ("and", False, ""),
                           ("Anselm", True, "person"), (",", False, "")])
    _prose(d, p, 54, 220, [("This letter confirms the services we will provide for your 2025 returns.", False, "")])
    _prose(d, p, 54, 236, [("Our fee is $4,800, payable in two installments, and covers federal and California filings.",
                            False, "")])
    _prose(d, p, 54, 252, [("Dr.", False, ""), ("Selvaraj-Hoang", True, "person"),
                           ("will provide the K-1s from the medical practice by March 1.", False, "")])
    _prose(d, p, 54, 268, [("Please reach us at (408) 555-0127 or engagements@larkspur.example with questions.",
                            False, "")])
    _prose(d, p, 54, 300, [("Sincerely,", False, "")])
    d.text(p, 54, 330, "Rowan Delacroix", size=10, color=BLACK, pii=True, category="person")
    d.text(p, 135, 330, ", CPA", size=10, color=BLACK, category="software_text")
    d.text(p, 54, 343, "Partner", size=10, color=BLACK, category="software_text")
    d.text(p, 54, 380, "Acknowledged and agreed:", size=10, color=BLACK, category="software_text")
    d.value(p, 54, 404, "Priyanka Selvaraj-Hoang", "person", size=10)
    d.text(p, 260, 404, "Date: 01/20/2026", size=10, color=BLACK, category="software_text")
    d.value(p, 54, 420, "Anselm Hoang", "person", size=10)
    return d


def build_efile_authorization(path: Path) -> FormDoc:
    d = FormDoc("efile_authorization")
    p = d.page()
    d.label(p, 54, 50, "Form 8879  IRS e-file Signature Authorization", 11)
    d.label(p, 54, 64, "Department of the Treasury Internal Revenue Service", 8)
    d.label(p, 54, 92, "Taxpayer's name")
    d.label(p, 360, 92, "Social security number")
    d.value(p, 54, 106, "Lucinda M. Brightwater", "person")
    d.value(p, 360, 106, "618-22-4093", "ssn")
    d.label(p, 54, 126, "Spouse's name")
    d.label(p, 360, 126, "Spouse's social security number")
    d.value(p, 54, 140, "Oren Brightwater", "person")
    d.value(p, 360, 140, "618-22-7710", "ssn")
    d.label(p, 54, 170, "Part I  Tax Return Information - Tax Year Ending December 31, 2025", 9)
    lines = [("1 Adjusted gross income", "612,440"), ("2 Total tax", "151,207"),
             ("3 Federal income tax withheld", "139,880"), ("4 Amount you owe", "11,327")]
    for i, (cap, amt) in enumerate(lines):
        d.label(p, 54, 188 + 14 * i, cap, 8)
        d.value(p, 450, 188 + 14 * i, amt, "money", pii=False, size=9)
    d.label(p, 54, 260, "Part II  Taxpayer Declaration and Signature Authorization", 9)
    d.label(p, 54, 276, "Your signature", 8)
    d.label(p, 300, 276, "Date", 8)
    d.value(p, 300, 290, "03/02/2026", "software_value", pii=False, size=9)
    d.label(p, 54, 318, "ERO firm name", 8)
    d.value(p, 54, 332, "LARKSPUR TAX ADVISORY LLP", "employer", size=9)
    d.label(p, 360, 318, "Firm's EIN", 8)
    d.value(p, 360, 332, "94-3381120", "ein_firm", size=9)
    d.label(p, 54, 352, "ERO's signature", 8)
    d.label(p, 360, 352, "PTIN", 8)
    d.value(p, 360, 366, "P01928374", "id", size=9)
    return d


CORPUS: dict[str, Callable[[Path], FormDoc]] = {
    "brokerage_1099": build_brokerage_1099,
    "bank_statement": build_bank_statement,
    "rsu_statement": build_rsu_statement,
    "engagement_letter": build_engagement_letter,
    "efile_authorization": build_efile_authorization,
}


def build_all(directory: Path) -> dict[str, tuple[str, list[Item]]]:
    directory.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, builder in CORPUS.items():
        path = directory / f"{name}.pdf"
        doc = builder(path)
        out[name] = (doc.save(path), doc.items)
    return out
