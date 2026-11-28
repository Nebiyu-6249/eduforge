"""A quick look inside an uploaded file for signs that it is somebody's real work.

The hosted prototype has no sign-in. Its banner asks for sample syllabuses, but
a teacher trying the tool naturally reaches for the syllabus they actually
teach, and then their name, their university address and their office hours are
on a public URL.

So before the file is stored, its text is skimmed for a university address. If
one is there, the upload stops and offers a choice rather than refusing: the
person may have good reason, and a tool that simply says no gets worked around.

This is deliberately shallow and fast. It reads the DOCX body or the first
pages of a PDF, not the whole document, because the real parse happens in the
job afterwards. Missing a case costs a warning, not safety: nothing here is a
security control.
"""

from __future__ import annotations

import io
import re
import zipfile

# The university's own domain. Anything here is a real person's address.
UNIVERSITY_DOMAINS = ("aurak.ac.ae",)

# Reserved for examples, so they can never reach anyone.
SAMPLE_DOMAINS = ("example.edu", "example.com", "example.org", "example.net")

_ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
_PDF_PAGES = 3  # a syllabus names its instructor on the first page


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = [n for n in z.namelist() if n.startswith("word/") and n.endswith(".xml")]
        text = " ".join(z.read(n).decode("utf-8", "ignore") for n in parts[:12])
    return re.sub(r"<[^>]+>", " ", text)


def _pdf_text(data: bytes) -> str:
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return " ".join((p.extract_text() or "") for p in pdf.pages[:_PDF_PAGES])
    except Exception:  # noqa: BLE001 - any unreadable PDF falls back to its bytes
        # A PDF whose text cannot be read quickly still often carries the
        # address in the clear in its byte stream.
        return data[:2_000_000].decode("latin-1", "ignore")


def text_of(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    try:
        if name.endswith((".docx", ".dotx")):
            return _docx_text(data)
        if name.endswith(".pdf"):
            return _pdf_text(data)
    except Exception:  # noqa: BLE001 - a file we cannot skim is simply not scanned
        return ""
    return data[:1_000_000].decode("utf-8", "ignore")


def university_addresses(filename: str, data: bytes, domains: tuple[str, ...] = UNIVERSITY_DOMAINS) -> list[str]:
    """University addresses in the file, lowercased, without repeats."""
    found: list[str] = []
    for address in _ADDRESS.findall(text_of(filename, data)):
        low = address.lower()
        domain = low.split("@")[-1]
        if domain in SAMPLE_DOMAINS or low in found:
            continue
        if any(domain == d or domain.endswith("." + d) for d in domains):
            found.append(low)
    return found


WARNING = ("This looks like a real AURAK syllabus. The demo is public: use a sample syllabus instead.")
