"""Ingest: HDFS -> MongoDB (raw documents) and MySQL (9-table relational model).

    python ingest/ingest.py
"""
import datetime as dt
import json
import os
import re
from pathlib import Path

import pymysql
from pymongo import MongoClient

from common import read_jsonl, split_ingredients

SOURCES = {
    "bfarm": "https://anwendungen.pharmnet-bund.de/lieferengpassmeldungen/",
    "dailymed": "https://dailymed.nlm.nih.gov/dailymed/",
    "clinicaltrials": "https://clinicaltrials.gov/",
}
SCHEMA = Path(__file__).with_name("schema.sql")


# ---------- value parsing ----------
def date_de(s):            # '31.12.2026'
    try:
        return dt.datetime.strptime((s or "").strip(), "%d.%m.%Y").date()
    except ValueError:
        return None


def date_us(s):            # 'May 19, 2008'
    try:
        return dt.datetime.strptime((s or "").strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def date_iso(s):           # '2020-04' or '2020-04-15'
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", s or "")
    return dt.date(int(m[1]), int(m[2]), int(m[3] or 1)) if m else None


def yes(s):
    s = (s or "").strip().lower()
    return True if s in ("ja", "yes", "true", "x") else False if s in ("nein", "no", "false") else None


def js(value):
    """list -> JSON text for a JSON column; None stays None."""
    return json.dumps(value) if value is not None else None


# ---------- load ----------
def load_hdfs():
    data = {}
    for src in SOURCES:
        try:
            data[src] = read_jsonl(f"/data/raw/{src}/latest.jsonl")
        except Exception as e:  # source not crawled yet
            print(f"WARN no HDFS data for {src}: {e}")
            data[src] = []
        print(f"HDFS {src}: {len(data[src])} records")
    return data


def to_mongo(db, data):
    now = dt.datetime.now(dt.timezone.utc)
    plan = {
        "bfarm_shortages": (data["bfarm"], lambda d: {"pzn": d["pzn"], "enr": d.get("enr")}),
        "dailymed_labels": ([d for d in data["dailymed"] if d.get("kind") == "label"], lambda d: {"setid": d["setid"]}),
        "dailymed_media": ([d for d in data["dailymed"] if d.get("kind") == "media"], lambda d: {"url": d["url"]}),
        "clinical_trials": (data["clinicaltrials"], lambda d: {"nct_id": d["nct_id"]}),
    }
    for coll, (docs, key) in plan.items():
        for d in docs:  # upsert = re-running the ingest never duplicates
            db[coll].replace_one(key(d), {**d, "_ingested_at": now}, upsert=True)
        print(f"MongoDB {coll}: {db[coll].count_documents({})} documents")


def run_schema(cur):
    """Create the 9 tables if they're not there yet. Normally the mysql container
    already did this on first boot, so this is just a safety check for local test
    runs. Safe to call twice: CREATE TABLE IF NOT EXISTS skips what already exists,
    and "already have this index" errors on a second run are just ignored."""
    for stmt in SCHEMA.read_text().split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        try:
            cur.execute(stmt)
        except Exception as e:
            if "Duplicate" not in str(e):
                raise


def to_mysql(conn, data):
    cur = conn.cursor()

    src_id = {}
    for name, url in SOURCES.items():
        cur.execute(
            "INSERT INTO sources (name, base_url, last_ingest) VALUES (%s, %s, NOW()) "
            "ON DUPLICATE KEY UPDATE last_ingest = NOW(), source_id = LAST_INSERT_ID(source_id)",
            (name, url))
        src_id[name] = cur.lastrowid

    ing_cache = {}

    def ingredient(name):
        if name not in ing_cache:
            cur.execute(
                "INSERT INTO active_ingredients (name) VALUES (%s) "
                "ON DUPLICATE KEY UPDATE ingredient_id = LAST_INSERT_ID(ingredient_id)", (name,))
            ing_cache[name] = cur.lastrowid
        return ing_cache[name]

    # BfArM -> drug_products, product_ingredients, shortages
    for r in data["bfarm"]:
        cur.execute(
            "INSERT INTO drug_products (pzn, name, atc_code) VALUES (%s, %s, %s) "
            "ON DUPLICATE KEY UPDATE name = VALUES(name), atc_code = VALUES(atc_code), "
            "product_id = LAST_INSERT_ID(product_id)",
            (r["pzn"], r.get("am_bezeichnung"), r.get("atc") or None))
        pid = cur.lastrowid
        for ing in split_ingredients(r.get("wirkstoffe")):
            cur.execute(
                "INSERT IGNORE INTO product_ingredients (product_id, ingredient_id) VALUES (%s, %s)",
                (pid, ingredient(ing)))
        cur.execute(
            """INSERT INTO shortages (product_id, source_id, enr, report_type, start_date, end_date,
                                      last_report_date, reason, hospital_relevant)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE report_type = VALUES(report_type),
                 start_date = VALUES(start_date), end_date = VALUES(end_date),
                 last_report_date = VALUES(last_report_date), reason = VALUES(reason),
                 hospital_relevant = VALUES(hospital_relevant)""",
            (pid, src_id["bfarm"], r.get("enr"), r.get("meldungsart"), date_de(r.get("beginn")),
             date_de(r.get("ende")), date_de(r.get("datum_der_letzten_meldung")),
             r.get("art_des_grundes"), yes(r.get("kkh_relevant"))))

    # DailyMed -> drug_labels, media
    label_id = {}
    for d in (d for d in data["dailymed"] if d.get("kind") == "label"):
        cur.execute(
            """INSERT INTO drug_labels (setid, source_id, ingredient_id, title, packager, category, updated_on, url)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE title = VALUES(title), packager = VALUES(packager),
                 category = VALUES(category), updated_on = VALUES(updated_on),
                 label_id = LAST_INSERT_ID(label_id)""",
            (d["setid"], src_id["dailymed"], ingredient(d["ingredient"]), d.get("title"), d.get("packager"),
             d.get("category"), date_us(d.get("updated")), d.get("url")))
        label_id[d["setid"]] = cur.lastrowid
    for m in (d for d in data["dailymed"] if d.get("kind") == "media"):
        if m["setid"] in label_id:
            cur.execute(
                """INSERT IGNORE INTO media (label_id, url, hdfs_path, content_type, size_bytes, sha256)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (label_id[m["setid"]], m["url"], m["hdfs_path"], m.get("content_type"),
                 m.get("size_bytes"), m.get("sha256")))

    # ClinicalTrials.gov -> clinical_trials
    trial_id = {}
    trial_interventions = {}
    for t in data["clinicaltrials"]:
        cur.execute(
            """INSERT INTO clinical_trials (nct_id, source_id, title, status, phases, sponsor, start_date,
                                            enrollment, conditions, interventions, url)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE title = VALUES(title), status = VALUES(status),
                 phases = VALUES(phases), sponsor = VALUES(sponsor), start_date = VALUES(start_date),
                 enrollment = VALUES(enrollment), conditions = VALUES(conditions),
                 interventions = VALUES(interventions), trial_id = LAST_INSERT_ID(trial_id)""",
            (t["nct_id"], src_id["clinicaltrials"], t.get("title"), t.get("status"), js(t.get("phases") or []),
             t.get("sponsor"), date_iso(t.get("start_date")), t.get("enrollment"),
             js(t.get("conditions") or []), js(t.get("interventions") or []), t.get("url")))
        trial_id[t["nct_id"]] = cur.lastrowid
        trial_interventions[t["nct_id"]] = t.get("interventions") or []

    # trial_ingredients: check each trial's intervention names against our ingredient
    # list and link the ones that match (simple substring match, done in Python since
    # the intervention names don't follow a fixed format)
    for nct_id, interventions in trial_interventions.items():
        tid = trial_id[nct_id]
        for iv in interventions:
            iv_lower = (iv or "").lower()
            for name, iid in ing_cache.items():
                if name in iv_lower:
                    cur.execute(
                        "INSERT IGNORE INTO trial_ingredients (trial_id, ingredient_id) VALUES (%s, %s)",
                        (tid, iid))

    conn.commit()

    for table in ("sources", "active_ingredients", "drug_products", "product_ingredients", "shortages",
                  "drug_labels", "media", "clinical_trials", "trial_ingredients"):
        cur.execute(f"SELECT count(*) FROM {table}")
        print(f"MySQL {table}: {cur.fetchone()[0]} rows")


def main(what="all"):
    """what: 'all' (default), 'mongo' or 'mysql' -- so the two halves can be run
    separately, on different machines if the team wants to split the work."""
    e = os.environ
    data = load_hdfs()

    if what in ("all", "mongo"):
        mongo = MongoClient(e.get("MONGO_URL") or
                            f"mongodb://{e['MONGO_INITDB_ROOT_USERNAME']}:{e['MONGO_INITDB_ROOT_PASSWORD']}@localhost:27017")
        to_mongo(mongo["medshortage"], data)

    if what in ("all", "mysql"):
        conn = pymysql.connect(
            host=e.get("MYSQL_HOST", "localhost"),
            user=e.get("MYSQL_USER", "root"),
            password=e.get("MYSQL_PASSWORD") or e.get("MYSQL_ROOT_PASSWORD"),
            database=e.get("MYSQL_DATABASE", "medshortage"),
            autocommit=False,
        )
        try:
            run_schema(conn.cursor())
            to_mysql(conn, data)
        finally:
            conn.close()


if __name__ == "__main__":
    import sys
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    if arg not in ("all", "mongo", "mysql"):
        sys.exit("usage: python ingest/ingest.py [all|mongo|mysql]")
    main(arg)
