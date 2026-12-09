"""Site 1: BfArM drug shortage register (dynamic JSF page, paging by form postback).

    scrapy runspider crawler/spiders/bfarm.py
"""
import re

import scrapy
from bs4 import BeautifulSoup

from common import POLITE, put

START = "https://anwendungen.pharmnet-bund.de/lieferengpassmeldungen/faces/public/meldungen.xhtml"


def norm(header):
    """'AM-Bezeichnung' -> 'am_bezeichnung', 'Datum der letzten Meldung' -> 'datum_der_letzten_meldung'"""
    return re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_")


def parse_table(html):
    """Return (rows, total).

    The page has two tables with a PZN header: the search filter at the top
    (its headers end with a colon, "PZN:") and the results table below it. The
    results table's header cells carry ids like meldungenForm:le_table:j_idt144,
    so that id marks the real columns. Rows are matched by cell count, which
    skips the expanded detail rows.
    """
    soup = BeautifulSoup(html, "html.parser")
    m = re.search(r"gefundene Lieferengp\w+:\s*(\d+)", soup.get_text(" "))
    total = int(m.group(1)) if m else None

    header_cells = [th for th in soup.find_all("th") if "le_table" in (th.get("id") or "")]
    if not header_cells:
        table = next((t for t in soup.find_all("table")
                      if any(th.get_text(strip=True) == "PZN" for th in t.find_all("th"))), None)
        header_cells = table.find_all("th") if table else []
    if not header_cells:
        return [], total
    headers = [norm(th.get_text(" ", strip=True)) for th in header_cells]

    rows = []
    for tr in soup.find_all("tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        if len(cells) == len(headers) + 1:   # leading "Details" expander cell
            cells = cells[1:]
        if len(cells) != len(headers):
            continue
        row = dict(zip(headers, cells))
        row.pop("details", None)
        if row.get("pzn"):
            rows.append(row)
    return rows, total


class BfarmSpider(scrapy.Spider):
    name = "bfarm"
    start_urls = [START]
    custom_settings = {**POLITE, "DOWNLOAD_DELAY": 3}
    PAGE_SIZE = 25

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.seen, self.page_no = set(), 0

    def parse(self, response):
        self.page_no += 1
        put(f"/data/raw/bfarm/pages/page_{self.page_no:03d}.html", response.body)

        rows, total = parse_table(response.text)
        new = [r for r in rows if (r["pzn"], r.get("enr")) not in self.seen]
        if not new:
            self.logger.info("No new rows on page %d; stopping.", self.page_no)
            return
        for r in new:
            self.seen.add((r["pzn"], r.get("enr")))
            yield {**r, "source_url": START}
        self.logger.info("%d / %s rows", len(self.seen), total)

        if total and len(self.seen) >= total:
            return

        # Trinidad paging: the "Naechste 25" link runs
        #   _navSubmit('meldungenForm', 'goto', 'meldungenForm:le_table', 1, '26')
        # which fills the form's hidden source/event/value fields and posts it.
        # value is the 1-based row number the next page starts at.
        next_start = self.page_no * self.PAGE_SIZE + 1
        yield scrapy.FormRequest.from_response(
            response,
            formid="meldungenForm",
            formdata={
                "source": "meldungenForm:le_table",
                "event": "goto",
                "value": str(next_start),
            },
            dont_click=True,
            callback=self.parse,
            dont_filter=True,
        )
