import logging

from bs4 import BeautifulSoup

from jail_roster.scrapers.base import Inmate, http_get

log = logging.getLogger(__name__)

URL = "https://www.broadwatercountysheriff.org/roster.php"
JAIL_NAME = "Broadwater County"
PAGE_STEP = 10  # roster shows 10 per page; ?grp=N*10 is page N
MAX_PAGES = 50


def _parse_page(soup: BeautifulSoup) -> list[dict]:
    inmates: list[dict] = []

    for div in soup.find_all("div", class_="inmate_div"):
        name_tag = div.find("strong", class_="ptitles")
        if not name_tag:
            continue

        raw_name = name_tag.get_text(strip=True)
        if "," in raw_name:
            last, rest = raw_name.split(",", 1)
            parts = rest.strip().split()
            first = parts[0] if parts else ""
            middle = " ".join(parts[1:]) if len(parts) > 1 else ""
        else:
            last, first, middle = raw_name, "", ""

        booking_date = ""
        charges = ""
        bond = ""

        for row in div.find_all("div", class_="row"):
            label = row.find("strong", class_="inmate_data_bold")
            if not label:
                continue
            label_text = label.get_text(strip=True).rstrip(":")
            content = row.find("span", class_="text2")
            if not content:
                continue
            value = content.get_text(" ", strip=True)

            if "Booking Date" in label_text:
                booking_date = value
            elif "Charges" in label_text:
                charges = value
            elif "Bond" in label_text:
                if "unavailable" not in value.lower():
                    bond = value

        inmate = Inmate(
            jail=JAIL_NAME,
            last_name=last.strip(),
            first_name=first.strip(),
            middle_name=middle.strip(),
            booking_date=booking_date,
            charges=charges,
            bond=bond,
        )
        inmates.append(inmate.to_dict())

    return inmates


def scrape() -> list[dict]:
    log.info("Scraping %s...", JAIL_NAME)

    inmates: dict[tuple, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        resp = http_get(URL, params={"grp": page * PAGE_STEP})
        resp.raise_for_status()

        page_inmates = _parse_page(BeautifulSoup(resp.text, "lxml"))
        new = 0
        for i in page_inmates:
            key = (i["last_name"], i["first_name"], i["middle_name"], i["booking_date"])
            if key not in inmates:
                inmates[key] = i
                new += 1
        # Past the last page the site returns an empty list; stop on no new records too
        # in case it ever starts repeating a page instead.
        if not new:
            break

    log.info("Found %d inmates in %s", len(inmates), JAIL_NAME)
    return list(inmates.values())
