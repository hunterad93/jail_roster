import io
import logging
import re

import pdfplumber

from jail_roster.scrapers.base import Inmate, http_get

log = logging.getLogger(__name__)

URL = "https://www.lakemt.gov/DocumentCenter/View/816/Jail_Roster"
JAIL_NAME = "Lake County"

INMATE_RE = re.compile(
    r"^([A-Z][A-Z' -]*[A-Z]),\s+([A-Z][A-Z'-]+(?:\s+[A-Z][A-Z'-]+)*)\s*"
    r"(\d{2}-\d+)\s+"
    r"(\d{1,3})\s+"
    r"(\S+(?:\s+or)?\s*\S*)\s+"  # race (may be "Black or", "American")
    r"(Male|Female)\s+"
    r"(\d+)\s+"
    r"(\d{2}/\d{2}/\d{2})\s+"
    r"(\S+)"
)

# Fallback for inmate rows INMATE_RE misses (unexpected race/sex/agency values, odd
# punctuation in names): any left-column line with a jacket # and a booking date is an
# inmate row. Only name and booking date are needed.
LOOSE_INMATE_RE = re.compile(
    r"^(\D+?)\s*\d{2}-\d+\s+.*?(\d{2}/\d{2}/\d{2})\b"
)

CHARGE_RE = re.compile(r"^\d{2}-\d+-\d+|^[A-Z]{2,3}\s+Hold")


# Charges column starts around x=469; everything left of this is the inmate row.
CHARGES_X = 460
# A charges cell starts ~6pt above its name line (wrapped cells are top-aligned
# while the name is vertically offset), so a charge line belongs to the last
# inmate whose name line is at most this far below it.
CHARGE_LEAD = 8


def _page_lines(page) -> list[tuple[float, str, str]]:
    """Group words into visual lines: (top, left-column text, charges-column text)."""
    rows: dict[float, list[dict]] = {}
    for w in page.extract_words():
        top = round(w["top"], 1)
        key = next((t for t in rows if abs(t - top) < 1), top)
        rows.setdefault(key, []).append(w)

    lines = []
    for top in sorted(rows):
        words = sorted(rows[top], key=lambda w: w["x0"])
        left = " ".join(w["text"] for w in words if w["x0"] < CHARGES_X)
        right = " ".join(w["text"] for w in words if w["x0"] >= CHARGES_X)
        lines.append((top, left, right))
    return lines


def scrape() -> list[dict]:
    log.info("Scraping %s...", JAIL_NAME)
    resp = http_get(URL)
    resp.raise_for_status()

    pdf = pdfplumber.open(io.BytesIO(resp.content))

    inmates: list[dict] = []
    charges: list[list[str]] = []
    expected_total = None

    for page in pdf.pages:
        lines = _page_lines(page)
        name_tops = []
        for top, left, _ in lines:
            if total := re.match(r"Total Records:\s*(\d+)", left):
                expected_total = int(total.group(1))
            if match := INMATE_RE.match(left):
                last = match.group(1)
                first_middle = match.group(2)
                booking_date = match.group(8)
            elif match := LOOSE_INMATE_RE.match(left):
                log.warning("%s: row did not match INMATE_RE, parsed loosely: %r", JAIL_NAME, left)
                last, _, first_middle = match.group(1).partition(",")
                booking_date = match.group(2)
            else:
                continue
            first_middle = first_middle.strip().split()
            inmates.append(Inmate(
                jail=JAIL_NAME,
                last_name=last.strip(),
                first_name=first_middle[0] if first_middle else "",
                middle_name=" ".join(first_middle[1:]),
                booking_date=booking_date,
            ).to_dict())
            charges.append([])
            name_tops.append((top, len(inmates) - 1))

        for top, left, right in lines:
            if not right or left.startswith(("Roster Printed", "Last, First")) or right.startswith("Page "):
                continue
            owner = None
            for name_top, idx in name_tops:
                if name_top - CHARGE_LEAD <= top:
                    owner = idx
            if owner is None:
                # Continuation from the previous page, above this page's first inmate
                owner = len(inmates) - len(name_tops) - 1
                if owner < 0:
                    continue
            if charges[owner] and not CHARGE_RE.match(right):
                charges[owner][-1] += " " + right  # wrapped continuation
            else:
                charges[owner].append(right)

    for inmate, c in zip(inmates, charges):
        inmate["charges"] = "; ".join(c)

    if expected_total is not None and expected_total != len(inmates):
        log.warning("%s: parsed %d inmates but PDF says Total Records: %d",
                    JAIL_NAME, len(inmates), expected_total)

    log.info("Found %d inmates in %s", len(inmates), JAIL_NAME)
    return inmates
