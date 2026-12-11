"""Site 2: DailyMed (US National Library of Medicine), drug labels + label images (media).

For each active ingredient that is in shortage in Germany (read from HDFS, output of bfarm.py),
search DailyMed, open the first few label pages, and download their images to HDFS.

    scrapy runspider crawler/spiders/dailymed.py
"""
import os
import re
from collections import Counter
from urllib.parse import parse_qs, quote_plus, urlparse

import scrapy
from bs4 import BeautifulSoup

from common import POLITE, put, read_jsonl, split_ingredients

BASE = "https://dailymed.nlm.nih.gov/dailymed/"
MAX_ING = int(os.environ.get("MAX_INGREDIENTS", 100))
PER_ING = int(os.environ.get("LABELS_PER_INGREDIENT", 3))
MAX_IMAGES_PER_LABEL = 4


def ingredients_in_shortage(rows):
    """Most frequently short active ingredients, e.g. 'Amoxicillin, Clavulansäure' -> 2 ingredients."""
    c = Counter()
    for r in rows:
        c.update(split_ingredients(r.get("wirkstoffe")))
    return [i for i, _ in c.most_common(MAX_ING)]


def parse_search(html):
    """setids of label pages in a search result page (order kept, no duplicates)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select('a[href*="drugInfo.cfm?setid="]'):
        sid = parse_qs(urlparse(a["href"]).query).get("setid", [None])[0]
        if sid and sid not in out:
            out.append(sid)
    return out


def parse_label(html):
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    h1 = soup.find("h1")
    title = re.sub(r"^Label:\s*", "", h1.get_text(" ", strip=True)) if h1 else None

    def after(label):
        """Text that follows 'Label:' inside the same small block, e.g. <li><b>Packager:</b> Acme</li>."""
        node = soup.find(string=re.compile(re.escape(label)))
        if not node:
            return None
        block = node.find_parent(["li", "p", "div", "td", "dd", "span"]) or node.parent
        value = block.get_text(" ", strip=True).split(label, 1)[-1].strip()
        return value or None

    updated = re.search(r"Updated\s+([A-Z][a-z]+ \d{1,2}, \d{4})", text)
    images = []
    for img in soup.select('img[src*="image.cfm"]'):
        src = img["src"] if img["src"].startswith("http") else BASE + img["src"].lstrip("/").removeprefix("dailymed/")
        if src not in images:
            images.append(src)
    return {
        "title": title,
        "packager": after("Packager:"),
        "category": after("Category:"),
        "updated": updated.group(1) if updated else None,
        "image_urls": images[:MAX_IMAGES_PER_LABEL],
    }


class DailymedSpider(scrapy.Spider):
    name = "dailymed"
    custom_settings = POLITE

    async def start(self):   # Scrapy 2.13+ replaced start_requests() with start()
        for ing in ingredients_in_shortage(read_jsonl("/data/raw/bfarm/latest.jsonl")):
            url = f"{BASE}search.cfm?labeltype=all&query={quote_plus(ing)}&pagesize=20"
            yield scrapy.Request(url, self.parse_search, cb_kwargs={"ingredient": ing})

    def parse_search(self, response, ingredient):
        for sid in parse_search(response.text)[:PER_ING]:
            yield scrapy.Request(f"{BASE}drugInfo.cfm?setid={sid}", self.parse_label,
                                 cb_kwargs={"ingredient": ingredient, "setid": sid})

    def parse_label(self, response, ingredient, setid):
        put(f"/data/raw/dailymed/pages/{setid}.html", response.body)
        label = parse_label(response.text)
        yield {"kind": "label", "setid": setid, "ingredient": ingredient, "url": response.url, **label}
        for src in label["image_urls"]:
            yield scrapy.Request(src, self.save_image, cb_kwargs={"setid": setid})

    def save_image(self, response, setid):
        name = parse_qs(urlparse(response.url).query).get("name", ["image.jpg"])[0]
        path = f"/data/media/dailymed/{setid}/{name}"
        size, sha = put(path, response.body)
        yield {"kind": "media", "setid": setid, "url": response.url, "hdfs_path": path,
               "content_type": response.headers.get("Content-Type", b"").decode(),
               "size_bytes": size, "sha256": sha}
