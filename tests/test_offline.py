"""Offline check of the parsers and the HDFS->DB ingest, no cluster or internet needed.

    HDFS_LOCAL_DIR=/tmp/fakehdfs MYSQL_HOST=localhost MYSQL_USER=root MYSQL_PASSWORD=... MYSQL_DATABASE=medshortage python tests/test_offline.py
Without MYSQL_DATABASE only the parsers are checked. MongoDB is replaced by mongomock if installed.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "crawler"), str(ROOT / "crawler/spiders"), str(ROOT / "ingest")]
os.environ.setdefault("HDFS_LOCAL_DIR", "/tmp/fakehdfs")

from bfarm import parse_table                                         # noqa: E402
from clinicaltrials import parse_study                               # noqa: E402
from common import read_jsonl, save_items, split_ingredients         # noqa: E402
from dailymed import ingredients_in_shortage, parse_label, parse_search  # noqa: E402

BFARM_HTML = """<p>gefundene Lieferengpässe: 3</p><form><table>
<tr><th>Details</th><th>PZN</th><th>ENR</th><th>Meldungsart</th><th>Beginn</th><th>Ende</th>
<th>Datum der letzten Meldung</th><th>Art des Grundes</th><th>AM-Bezeichnung</th><th>ATC</th>
<th>Wirkstoffe</th><th>KKH-relevant</th></tr>
<tr><td>+</td><td>01234567</td><td>2100001</td><td>Erstmeldung</td><td>01.10.2026</td><td>31.03.2027</td>
<td>01.10.2026</td><td>Produktionsproblem</td><td>Amoxicillin/Clavulansäure 875 mg</td><td>J01CR02</td>
<td>Amoxicillin, Clavulansäure</td><td>ja</td></tr>
<tr><td colspan="12">expanded details</td></tr>
<tr><td>+</td><td>07654321</td><td>2100002</td><td>Änderungsmeldung</td><td>15.11.2026</td><td>15.01.2027</td>
<td>16.11.2026</td><td>Sonstige</td><td>Salbutamol Spray</td><td>R03AC02</td><td>Salbutamol</td><td>nein</td></tr>
<tr><td>+</td><td>01111111</td><td>2100003</td><td>Erstmeldung</td><td>02.09.2026</td><td>02.01.2027</td>
<td>02.09.2026</td><td>Produktionsproblem</td><td>Amoxicillin 500 mg</td><td>J01CA04</td><td>Amoxicillin</td><td>ja</td></tr>
</table></form>"""

SEARCH_HTML = """<a href="https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=aaa-111">Amoxicillin capsule</a>
<a href="/dailymed/drugInfo.cfm?setid=aaa-111">dup</a>
<a href="https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=bbb-222">Amoxicillin tablet</a>"""

LABEL_HTML = """<h1>Label: AMOXICILLIN capsule</h1>
<ul><li><strong>Packager:</strong> Acme Pharma Inc.</li><li><strong>Category:</strong> HUMAN PRESCRIPTION DRUG LABEL</li></ul>
<p>Updated May 19, 2008</p>
<img src="/dailymed/image.cfm?name=image_1.jpg&setid=aaa-111">
<img src="https://dailymed.nlm.nih.gov/dailymed/image.cfm?name=pkg.jpg&setid=aaa-111">
<img src="/images/logo.png">"""

TRIAL_JSON = {"study": {"protocolSection": {
    "identificationModule": {"nctId": "NCT00000001", "briefTitle": "Amoxicillin for Otitis Media"},
    "statusModule": {"overallStatus": "RECRUITING", "startDateStruct": {"date": "2026-03"}},
    "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Uni Heidelberg"}},
    "designModule": {"phases": ["PHASE3"], "enrollmentInfo": {"count": 120}},
    "conditionsModule": {"conditions": ["Otitis Media"]},
    "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Amoxicillin"}]}}}}


def test_parsers():
    rows, total = parse_table(BFARM_HTML)
    assert total == 3 and [r["pzn"] for r in rows] == ["01234567", "07654321", "01111111"], rows
    assert rows[0]["am_bezeichnung"].startswith("Amoxicillin") and rows[0]["kkh_relevant"] == "ja"
    assert split_ingredients("Amoxicillin, Clavulansäure") == ["amoxicillin", "clavulansäure"]
    assert ingredients_in_shortage(rows)[0] == "amoxicillin"

    assert parse_search(SEARCH_HTML) == ["aaa-111", "bbb-222"]
    lab = parse_label(LABEL_HTML)
    assert lab["title"] == "AMOXICILLIN capsule", lab
    assert lab["packager"] == "Acme Pharma Inc.", lab
    assert lab["updated"] == "May 19, 2008"
    assert len(lab["image_urls"]) == 2 and all("image.cfm" in u for u in lab["image_urls"]), lab

    t = parse_study("NCT00000001", TRIAL_JSON, "<h1>x</h1>")
    assert t["status"] == "RECRUITING" and t["interventions"] == ["Amoxicillin"] and t["enrollment"] == 120, t
    assert parse_study("NCT2", {}, "<h1>Fallback title</h1>")["title"] == "Fallback title"
    return rows, lab, t


def test_ingest(rows, lab, trial):
    save_items("bfarm", rows)
    save_items("dailymed", [
        {"kind": "label", "setid": "aaa-111", "ingredient": "amoxicillin", "url": "u", **lab},
        {"kind": "media", "setid": "aaa-111", "url": lab["image_urls"][0], "hdfs_path": "/data/media/dailymed/aaa-111/image_1.jpg",
         "content_type": "image/jpeg", "size_bytes": 2048, "sha256": "0" * 64}])
    save_items("clinicaltrials", [trial])
    assert len(read_jsonl("/data/raw/bfarm/latest.jsonl")) == 3

    import mongomock
    import pymysql
    import ingest
    data = ingest.load_hdfs()
    db = mongomock.MongoClient()["medshortage"]
    ingest.to_mongo(db, data)
    ingest.to_mongo(db, data)                  # re-run must not duplicate
    assert db.bfarm_shortages.count_documents({}) == 3
    conn = pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"),
        user=os.environ.get("MYSQL_USER", "root"),
        password=os.environ.get("MYSQL_PASSWORD", ""),
        database=os.environ["MYSQL_DATABASE"],
    )
    try:
        ingest.run_schema(conn.cursor())
        ingest.to_mysql(conn, data)
        ingest.to_mysql(conn, data)             # idempotent
        cur = conn.cursor()
        def q(sql):
            cur.execute(sql)
            return cur.fetchone()[0]
        assert q("SELECT count(*) FROM shortages") == 3
        assert q("SELECT count(*) FROM product_ingredients") == 4
        assert q("SELECT count(*) FROM media") == 1
        assert q("SELECT count(*) FROM trial_ingredients") == 1
        assert q("SELECT hospital_relevant FROM shortages s JOIN drug_products p ON p.product_id = s.product_id WHERE pzn='01234567'") == 1
    finally:
        conn.close()


if __name__ == "__main__":
    parsed = test_parsers()
    print("parsers OK")
    if os.environ.get("MYSQL_DATABASE"):
        test_ingest(*parsed)
        print("ingest OK (HDFS -> MongoDB -> MySQL)")
