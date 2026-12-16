# Medicine Shortage Big Data Pipeline

A team project that crawls three dynamic medical websites, stores everything (records, raw pages,
images) on a **4-node Hadoop cluster built from our own PCs**, loads it into **MongoDB** and
**MySQL**, and answers 9 business questions about drug shortages in Germany.
Everything runs in **Docker**.

```
 ┌──────── PC 1 (node1, master) ────────┐   ┌─ PC 2 (node2) ─┐ ┌─ PC 3 (node3) ─┐ ┌─ PC 4 (node4) ─┐
 │ NameNode   ResourceManager           │   │                │ │                │ │                │
 │ DataNode   NodeManager   ◄─ worker 1 │   │ DataNode       │ │ DataNode       │ │ DataNode       │
 │ MongoDB    MySQL                     │   │ NodeManager    │ │ NodeManager    │ │ NodeManager    │
 │ crawler (on demand)                  │   │   worker 2     │ │   worker 3     │ │   worker 4     │
 └──────────────────┬───────────────────┘   └───────┬────────┘ └───────┬────────┘ └───────┬────────┘
                    └──────────── Tailscale private network (100.x.x.x) ─────────────────────┘

  Crawl (3 sites) ──► HDFS (replication 3) ──► ingest.py ──► MySQL (9 tables) ──► 9 SQL queries
                                                        └──► MongoDB (raw documents, extra) ──► 4 queries
```

## Requirement checklist

| Requirement | Where |
|---|---|
| Hadoop cluster, ≥ 4 workers, own PCs (not GCP), ≥ 1 worker per student PC | `docker-compose.yml`: every PC runs `datanode` + `nodemanager`; node1 also runs `namenode` + `resourcemanager` |
| Crawl ≥ 1000 records from ≥ 3 dynamic websites | `crawler/`: **1,257 records** = 548 BfArM shortages + 542 clinical trials + 167 DailyMed records (35 labels + 132 image records) |
| Media (images) | `crawler/spiders/dailymed.py` downloads drug label / package images: 126 image files (≈ 16 MB) in HDFS |
| Store everything on HDFS automatically | `crawler/common.py`: records, raw HTML/JSON pages and images are written to HDFS **while crawling** |
| Redundancy test (turn off 1 worker while reading and saving) | `tests/redundancy_test.sh`: node2 stopped, 164 operations OK, 0 failed; fsck HEALTHY, replication 3.0 |
| Database with ≥ 5 tables | `ingest/schema.sql`: 9 MySQL tables (+ MongoDB as an extra NoSQL layer, 4 collections) |
| Ingest from HDFS to the database | `ingest/ingest.py` |
| 7 business queries | 9 SQL queries in `queries/queries.sql` (+ 4 MongoDB queries in `queries/mongo_queries.js`); results in `query_results.txt`, charts in `charts/` |

## The three websites

| # | Website | Why it is dynamic | What we take | Tool |
|---|---|---|---|---|
| 1 | [BfArM Lieferengpassmeldungen](https://anwendungen.pharmnet-bund.de/lieferengpassmeldungen/faces/public/meldungen.xhtml) | JSF page; "Nächste 25" is a form postback with server state, not a link | German drug shortage reports | Scrapy + BeautifulSoup |
| 2 | [DailyMed](https://dailymed.nlm.nih.gov/dailymed/) (US NLM) | Query-driven search and label pages generated per request | US drug labels for each ingredient in shortage + **label images** | Scrapy + BeautifulSoup |
| 3 | [ClinicalTrials.gov](https://clinicaltrials.gov) | JavaScript single-page app: the HTML is empty until the browser runs JS | Clinical trials (status, phase, sponsor, interventions) | Playwright + BeautifulSoup |

**Ethics:** public data only, no patient data. `crawler/check_robots.py` stops the pipeline if any
robots.txt forbids our URLs (ClinicalTrials.gov forbids `/search?`, so we use its sitemap instead).
1 request at a time, 2–3 s delay, a User-Agent with our contact email.

## HDFS layout

```
/data/raw/bfarm/pages/page_001.html ...        raw pages as downloaded
/data/raw/bfarm/latest.jsonl                   parsed records (+ items_<date>.jsonl history)
/data/raw/dailymed/pages/<setid>.html
/data/raw/dailymed/latest.jsonl
/data/raw/clinicaltrials/pages/<NCT>.html|json
/data/raw/clinicaltrials/latest.jsonl
/data/media/dailymed/<setid>/<image>.jpg       images
/redundancy/...                                redundancy-test files
```

## Database design (MySQL, 9 tables)

```
 sources ─┬─< shortages >── drug_products ─< product_ingredients >─┐
          ├─< drug_labels ─< media                                 ├── active_ingredients
          └─< clinical_trials ─< trial_ingredients >───────────────┘
 drug_labels >── active_ingredients
```
`active_ingredients` links the three websites: a German shortage → its ingredient → US labels and
images → clinical trials testing that ingredient. MongoDB keeps the raw crawled documents
(`bfarm_shortages`, `dailymed_labels`, `dailymed_media`, `clinical_trials`) as a flexible landing zone.

---

# Setup (step by step)

### 1. Every team member, on their own Ubuntu VM
```bash
git clone https://github.com/aditih6/Data-Engineering-Project.git && cd Data-Engineering-Project
bash scripts/setup_node.sh       # installs Docker + Tailscale, joins the team network, prints your IP
```
One person creates the Tailscale network at tailscale.com and invites the other three
(free for up to 6 users). Collect the four `100.x.x.x` IPs.

### 2. Every member: configure this PC
```bash
cp .env.example .env
nano .env        # NODE_NAME=node1|node2|node3|node4 (different on each PC), the 4 IPs (same everywhere), passwords
```

### 3. Start the cluster
```bash
# node1 (master) first:
docker compose --profile master up -d --build
# node2, node3, node4:
docker compose up -d --build
```
The first build downloads Hadoop (~1 GB). Check that all 4 workers joined:
```bash
docker exec namenode hdfs dfsadmin -report | grep -E "Live datanodes|Name:"   # on node1 → 4 live
```
Web UIs from any team PC: HDFS `http://node1-ip:9870`, YARN `http://node1-ip:8088`.

### 4. Crawl → HDFS → MongoDB + MySQL (node1)
```bash
docker compose run --rm crawler bash run_pipeline.sh
docker exec namenode hdfs dfs -ls -R /data | head        # see the files on HDFS
docker exec namenode hdfs dfs -count /data               # how many files / bytes
```
Optional, to run it every night (node1, `crontab -e`; we did not set this up):
```
0 2 * * * cd ~/Data-Engineering-Project && docker compose run --rm crawler bash run_pipeline.sh >> pipeline.log 2>&1
```

### 5. Redundancy test (node1, with a teammate ready to stop their worker)
```bash
sudo SIZE_MB=4 DURATION=300 bash tests/redundancy_test.sh
# while it runs, on node2:
docker compose stop datanode nodemanager
```
The script reads (checking the MD5 every time) and writes test files for 5 minutes (we used 4 MB;
the 256 MB default is too slow over Tailscale), then shows
the dead node, the re-replication status (`fsck`) and how many operations succeeded.
Everything is saved to `redundancy_test.log` for your report. Restart the worker afterwards:
`docker compose start datanode nodemanager`.

### 6. Business queries (node1)
```bash
docker exec -i mysql mysql -u med -p medshortage < queries/queries.sql
docker exec -i mongo mongosh -u med -p <password> --authenticationDatabase admin --quiet medshortage < queries/mongo_queries.js
```

| # | Business question |
|---|---|
| Q1 | Which therapeutic areas (ATC groups) have the most shortages ongoing right now? |
| Q2 | Critical list: hospital-relevant shortages caused by production problems, longest first |
| Q3 | Supply risk: which ingredients in shortage have the fewest US manufacturers? |
| Q4 | Which drugs in shortage have been studied in clinical trials, and how did those trials end? |
| Q5 | Is the situation getting worse? New shortages per month + running total |
| Q6 | Which reasons cause the longest shortages, and how often do they hit hospitals? |
| Q7 | For which ingredients do we hold label images in HDFS, and how much storage do they use? |
| Q8 | Which are the largest clinical trials (by enrollment) studying an ingredient in shortage? |
| Q9 | How many records did we ingest from each source, and when? |

### Results (from `query_results.txt`)
| # | Result |
|---|---|
| Q1 | N05 psycholeptics 73 ongoing; L01 cancer drugs 36 (15 hospital-relevant); J01 antibiotics 30 |
| Q2 | Longest: Hydrocortison PANPHARMA and Accusol 35, 2019 → 2027, 3,105 days |
| Q3 | Quetiapine short in 42 German products; 0 US packagers matched (German vs English names) |
| Q4 | Buprenorphine 24 trials (23 completed) |
| Q5 | ≈ 6 new reports/month in 2024, ≈ 10 in 2025, 61 in Nov 2026; 548 in total (single snapshot, so ended shortages may be missing) |
| Q6 | Production problem: 230 reports, 508.6 days on average, 33.9 % hospital-relevant |
| Q7 | e.g. alprostadil, aprepitant, entecavir: 12 images each |
| Q8 | Simvastatin, NCT00000620, 10,251 patients |
| Q9 | BfArM 548 · ClinicalTrials 542 · DailyMed 35 labels |

---

## Offline test (no cluster, no internet)
```bash
pip install scrapy beautifulsoup4 lxml hdfs pymongo pymysql mongomock
HDFS_LOCAL_DIR=/tmp/fakehdfs MYSQL_HOST=localhost MYSQL_USER=root MYSQL_PASSWORD=pw MYSQL_DATABASE=medshortage python tests/test_offline.py
```

## Troubleshooting
- **A worker doesn't appear in `dfsadmin -report`:** check `tailscale ping node1` from that PC, that
  `.env` has the right `NODE_NAME` and IPs, and `docker logs datanode`.
- **BfArM crawl stops after page 1:** the site switched to AJAX paging. In DevTools → Network,
  click "Nächste 25" and add the extra form fields to `formdata` in `crawler/spiders/bfarm.py`.
- **ClinicalTrials.gov fields are empty:** the site changed its data format. Titles still come from
  the page; adjust the keys in `parse_study()` in `crawler/clinicaltrials.py`.
- **Few DailyMed hits:** German ingredient names often differ from US ones (e.g. *quetiapinfumarat* vs
  *quetiapine*), so only 35 labels were found. Mapping both sides to a standard code (ATC/RxNorm) would fix this.
- **"Data too long for column" during ingest:** use the current `ingest/schema.sql` (wider columns), or
  widen the column with `ALTER TABLE ... MODIFY ...` on an existing database.
