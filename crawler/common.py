"""Shared crawler settings + HDFS storage (WebHDFS on node1:9870).

Everything a crawler fetches goes straight to HDFS:
  /data/raw/<source>/pages/<id>.html|json   raw pages, as downloaded
  /data/raw/<source>/items_<date>.jsonl     parsed records (also copied to latest.jsonl)
  /data/media/<source>/<id>/<file>          images

For a dry run without the cluster: HDFS_LOCAL_DIR=/tmp/fakehdfs writes to a local folder instead.
"""
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

CONTACT = os.environ.get("CONTACT_EMAIL", "student@example.org")
UA = f"SRH-BigData-Student-Project/1.0 (+contact: {CONTACT})"

POLITE = {
    "USER_AGENT": UA,
    "ROBOTSTXT_OBEY": True,
    "DOWNLOAD_DELAY": 2,
    "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
    "AUTOTHROTTLE_ENABLED": True,
    "ITEM_PIPELINES": {"common.HdfsJsonlPipeline": 100},
    "LOG_LEVEL": "INFO",
}


def split_ingredients(text):
    """'Amoxicillin, Clavulansäure' -> ['amoxicillin', 'clavulansäure']"""
    parts = (p.strip().lower() for p in re.split(r"[,;/+]| und ", text or ""))
    return [p for p in parts if len(p) > 2]


class _LocalFS:
    """Same write/read as hdfs.InsecureClient, backed by a local folder (dry runs/tests)."""
    def __init__(self, root):
        self.root = Path(root)

    def write(self, path, data, overwrite=True):
        p = self.root / path.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())

    def read(self, path):
        return (self.root / path.lstrip("/")).read_bytes()

    def list(self, path):
        return sorted(p.name for p in (self.root / path.lstrip("/")).iterdir())


_client = None


def hdfs():
    global _client
    if _client is None:
        if os.environ.get("HDFS_LOCAL_DIR"):
            _client = _LocalFS(os.environ["HDFS_LOCAL_DIR"])
        else:
            from hdfs import InsecureClient
            _client = InsecureClient(os.environ.get("WEBHDFS_URL", "http://node1:9870"), user="root")
    return _client


def put(path, data):
    """Write bytes/str to HDFS (overwrites). Returns (size, sha256)."""
    raw = data if isinstance(data, bytes) else data.encode()
    hdfs().write(path, raw, overwrite=True)
    return len(raw), hashlib.sha256(raw).hexdigest()


def read_jsonl(path):
    c = hdfs()
    if isinstance(c, _LocalFS):
        text = c.read(path).decode()
    else:
        with c.read(path, encoding="utf-8") as r:
            text = r.read()
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def save_items(source, items):
    body = "".join(json.dumps(i, ensure_ascii=False, default=str) + "\n" for i in items)
    put(f"/data/raw/{source}/items_{dt.date.today()}.jsonl", body)
    put(f"/data/raw/{source}/latest.jsonl", body)


class HdfsJsonlPipeline:
    """Scrapy pipeline: collect items, write them to HDFS as JSONL when the spider finishes."""
    def open_spider(self, spider):
        self.items = []

    def process_item(self, item, spider):
        self.items.append(dict(item))
        return item

    def close_spider(self, spider):
        save_items(spider.name, self.items)
        spider.logger.info("Saved %d items to HDFS /data/raw/%s/latest.jsonl", len(self.items), spider.name)
