"""Write the fictional sample documents in knowledge_base/samples.

These are the only documents committed to the repository: short,
invented policies, one per knowledge-base folder, so a fresh clone has
something for document search and every access rule has a document to
apply to. Real company documents stay in secure storage (see README).

Run from the repository root with the backend's Python (PyMuPDF):

    python data_generation/build_sample_documents.py

It rewrites the PDFs and knowledge_base/samples/manifest.json. The
output is the same on every run, so the manifest only changes when the
text below does.
"""

from __future__ import annotations

import hashlib
import io
import json
from html import escape
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "knowledge_base" / "samples"
COLLECTION = "nexora_internal"
NOTICE = "Sample document. Fictional content for demonstrations and tests."
FIXED_DATE = "D:20261216000000Z"

# folder -> (file name, title, [(heading, [paragraph or "- item", ...])])
DOCUMENTS: dict[str, tuple[str, str, list[tuple[str, list[str]]]]] = {
    "company": (
        "Sample_Travel_Policy.pdf",
        "Business Travel Policy (Sample)",
        [
            ("Purpose", ["This policy explains how employees book and claim business travel."]),
            (
                "Booking",
                [
                    "Book travel at least 7 days ahead through the travel desk.",
                    "- Economy class for trips under 6 hours.",
                    "- Hotels up to INR 6,000 per night in metro cities.",
                ],
            ),
            (
                "Daily allowance",
                [
                    "Employees receive a daily allowance of INR 1,500 for meals and local transport.",
                    "Claims are filed within 15 days of returning, with receipts.",
                ],
            ),
        ],
    ),
    "employee_handbook": (
        "Sample_Code_of_Conduct.pdf",
        "Code of Conduct (Sample)",
        [
            ("Respect", ["Treat colleagues, customers and suppliers with courtesy at all times."]),
            (
                "Conflicts of interest",
                [
                    "Declare any personal interest in a supplier or customer to your manager in writing.",
                    "Gifts above INR 2,000 must be declined or reported to HR.",
                ],
            ),
            ("Reporting concerns", ["Report concerns to the ethics desk; reports can be anonymous."]),
        ],
    ),
    "hr": (
        "Sample_Leave_Policy.pdf",
        "Leave Policy (Sample)",
        [
            (
                "Annual leave",
                [
                    "Full-time employees earn 18 days of annual leave per calendar year.",
                    "Up to 6 unused days carry over to the next year.",
                ],
            ),
            ("Sick leave", ["Employees get 10 days of paid sick leave a year. More than 2 days in a row needs a doctor's note."]),
            ("Requests", ["Apply for leave in the HR portal at least 5 working days ahead."]),
        ],
    ),
    "it": (
        "Sample_Password_Policy.pdf",
        "Password Policy (Sample)",
        [
            (
                "Passwords",
                [
                    "Passwords are at least 12 characters long and never reused across systems.",
                    "Never share a password, including with IT staff.",
                ],
            ),
            ("Lost devices", ["Report a lost laptop or phone to the IT helpdesk within 1 hour."]),
        ],
    ),
    "finance": (
        "Sample_Invoice_Approval_SOP.pdf",
        "Invoice Approval Procedure (Sample)",
        [
            (
                "Approval limits",
                [
                    "- Up to INR 50,000: the department head approves.",
                    "- INR 50,001 to 5,00,000: the finance manager approves.",
                    "- Above INR 5,00,000: the CFO approves.",
                ],
            ),
            ("Payment terms", ["Approved invoices are paid within 30 days of the invoice date."]),
        ],
    ),
    "sales": (
        "Sample_Returns_SOP.pdf",
        "Customer Returns Procedure (Sample)",
        [
            (
                "Return window",
                [
                    "Customers may return unused products within 14 days of delivery.",
                    "Damaged deliveries are reported within 48 hours, with photos.",
                ],
            ),
            ("Refunds", ["Refunds are issued to the original payment method within 7 working days."]),
        ],
    ),
    "inventory": (
        "Sample_Stock_Count_SOP.pdf",
        "Stock Count Procedure (Sample)",
        [
            (
                "Cycle counts",
                [
                    "Each warehouse counts fast-moving items weekly and all other items monthly.",
                    "Differences above 2% are recounted by a second person.",
                ],
            ),
            ("Adjustments", ["The warehouse manager approves every stock adjustment in the ERP."]),
        ],
    ),
    "procurement": (
        "Sample_Vendor_Onboarding_SOP.pdf",
        "Vendor Onboarding Procedure (Sample)",
        [
            (
                "Documents",
                [
                    "New vendors submit their GST registration, PAN and bank details.",
                    "Procurement checks two trade references before the first order.",
                ],
            ),
            ("Review", ["Vendors are reviewed every 12 months on price, quality and delivery time."]),
        ],
    ),
}

CSS = """
body { font-family: sans-serif; font-size: 11pt; line-height: 1.45; color: #1d2422; }
h1 { font-size: 18pt; color: #00463c; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; color: #00463c; margin: 14pt 0 4pt 0; }
p { margin: 0 0 6pt 0; }
li { margin: 0 0 3pt 0; }
.notice { font-size: 9pt; color: #5b6663; margin-bottom: 12pt; }
"""


def _html(title: str, sections: list[tuple[str, list[str]]]) -> str:
    parts = [f"<h1>{escape(title)}</h1>", f'<p class="notice">{escape(NOTICE)}</p>']
    for heading, lines in sections:
        parts.append(f"<h2>{escape(heading)}</h2>")
        items = [line[2:] for line in lines if line.startswith("- ")]
        for line in lines:
            if not line.startswith("- "):
                parts.append(f"<p>{escape(line)}</p>")
        if items:
            parts.append("<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>")
    return "".join(parts)


def _write_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    story = pymupdf.Story(html=_html(title, sections), user_css=CSS)
    page_rect = pymupdf.paper_rect("a4")
    content = page_rect + (56, 64, -56, -64)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    more = True
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(content)
        story.draw(device)
        writer.end_page()
    writer.close()

    # Fixed metadata, so the same text always gives the same file.
    document = pymupdf.open(stream=buffer.getvalue(), filetype="pdf")
    document.set_metadata(
        {
            "title": title,
            "author": "NEXORA samples",
            "subject": NOTICE,
            "creator": "data_generation/build_sample_documents.py",
            "producer": "PyMuPDF",
            "creationDate": FIXED_DATE,
            "modDate": FIXED_DATE,
        }
    )
    document.subset_fonts()
    path.write_bytes(document.tobytes(garbage=4, deflate=True, no_new_id=True))
    document.close()


def main() -> None:
    manifest: dict[str, str] = {}
    for folder, (name, title, sections) in DOCUMENTS.items():
        path = SAMPLES / COLLECTION / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_pdf(path, title, sections)
        manifest[path.relative_to(SAMPLES).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        print(f"Wrote {path.relative_to(ROOT).as_posix()}")
    (SAMPLES / "manifest.json").write_text(
        json.dumps({"version": 1, "documents": manifest}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote knowledge_base/samples/manifest.json ({len(manifest)} documents)")


if __name__ == "__main__":
    main()
