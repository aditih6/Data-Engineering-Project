"""Site 3: ClinicalTrials.gov study pages (JavaScript single-page app, needs headless Chromium).

The study page HTML is an empty shell; the browser fills it in with JavaScript. Playwright renders
each page, captures the JSON the page loads for that study, and BeautifulSoup reads the rendered HTML.
Study URLs come from the public sitemap (robots.txt disallows /search?, so we never use search).

    python crawler/clinicaltrials.py
"""
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from common import UA, put, save_items

SITE = "https://clinicaltrials.gov"
MAX_TRIALS = int(os.environ.get("MAX_TRIALS", 600))
DELAY = 2  # robots.txt asks for >= 1 s


def study_urls(limit):
    """Walk the sitemap index until `limit` /study/NCT... URLs are found."""
    todo, urls, s = [f"{SITE}/assets/sitemap.xml"], [], requests.Session()
    s.headers["User-Agent"] = UA
    while todo and len(urls) < limit:
        root = ET.fromstring(s.get(todo.pop(0), timeout=60).content)
        for loc in (e.text.strip() for e in root.iter() if e.tag.endswith("loc") and e.text):
            if "/study/NCT" in loc:
                urls.append(loc)
            elif loc.endswith(".xml") or "/api/seo" in loc:
                todo.append(loc)
        time.sleep(DELAY)
    return urls[:limit]


def find(obj, key):
    """First value for `key` anywhere in nested JSON (the site wraps the study in a few layers)."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            r = find(v, key)
            if r is not None:
                return r
    return None


def parse_study(nct, data, html):
    h1 = BeautifulSoup(html, "html.parser").find("h1")
    interventions = find(data, "interventions") or []
    return {
        "nct_id": nct,
        "title": find(data, "briefTitle") or (h1.get_text(" ", strip=True) if h1 else None),
        "status": find(data, "overallStatus"),
        "phases": find(data, "phases") or [],
        "sponsor": (find(data, "leadSponsor") or {}).get("name"),
        "start_date": (find(data, "startDateStruct") or {}).get("date"),
        "enrollment": (find(data, "enrollmentInfo") or {}).get("count"),
        "conditions": find(data, "conditions") or [],
        "interventions": [i.get("name") for i in interventions if isinstance(i, dict) and i.get("name")],
        "url": f"{SITE}/study/{nct}",
    }


def main():
    from playwright.sync_api import sync_playwright

    rp = RobotFileParser(f"{SITE}/robots.txt")
    rp.read()
    urls = [u for u in study_urls(MAX_TRIALS) if rp.can_fetch(UA, u)]
    print(f"{len(urls)} study URLs allowed by robots.txt")

    items = []
    with sync_playwright() as p:
        page = p.chromium.launch().new_page(user_agent=UA)
        for n, url in enumerate(urls, 1):
            nct = re.search(r"NCT\d+", url).group()
            captured = []

            def grab(r):
                if nct in r.url and "json" in r.headers.get("content-type", ""):
                    captured.append(r)

            page.on("response", grab)
            try:
                page.goto(url, wait_until="networkidle", timeout=60_000)
                data = {}
                for r in captured:
                    try:
                        data = r.json()
                        break
                    except Exception:
                        pass
                html = page.content()
                put(f"/data/raw/clinicaltrials/pages/{nct}.html", html)
                if data:
                    put(f"/data/raw/clinicaltrials/pages/{nct}.json", json.dumps(data))
                items.append(parse_study(nct, data, html))
            except Exception as e:
                print(f"skip {nct}: {e}")
            finally:
                page.remove_listener("response", grab)
            if n % 50 == 0:
                print(f"{n}/{len(urls)} studies")
            time.sleep(DELAY)

    save_items("clinicaltrials", items)
    print(f"Saved {len(items)} trials to HDFS /data/raw/clinicaltrials/latest.jsonl")


if __name__ == "__main__":
    main()
