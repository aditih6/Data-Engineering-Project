# Rebuild clinicaltrials latest.jsonl from pages already saved on HDFS,
# so an interrupted crawl does not have to be repeated.
import json
from common import hdfs, save_items
from clinicaltrials import parse_study

PAGES = "/data/raw/clinicaltrials/pages"


def read_text(client, path):
    try:
        try:
            with client.read(path, encoding="utf-8") as r:
                return r.read()
        except TypeError:
            return client.read(path).decode()
    except Exception:
        return None


def main():
    client = hdfs()
    ncts = sorted({n.split(".")[0] for n in client.list(PAGES) if n.startswith("NCT")})
    print(len(ncts), "studies saved on HDFS")
    items = []
    for nct in ncts:
        html = read_text(client, PAGES + "/" + nct + ".html")
        if html is None:
            continue
        raw = read_text(client, PAGES + "/" + nct + ".json")
        items.append(parse_study(nct, json.loads(raw) if raw else {}, html))
    save_items("clinicaltrials", items)
    print("recovered", len(items), "records")


main()
