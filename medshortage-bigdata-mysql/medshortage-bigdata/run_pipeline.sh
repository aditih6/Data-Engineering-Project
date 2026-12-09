#!/usr/bin/env bash
# Full pipeline, run inside the crawler container on node1:
#   docker compose run --rm crawler bash run_pipeline.sh
# Crawl 3 sites -> HDFS (automatically, while crawling) -> MongoDB + MySQL
set -euo pipefail

python crawler/check_robots.py
scrapy runspider crawler/spiders/bfarm.py        # site 1: shortages (JSF)
scrapy runspider crawler/spiders/dailymed.py     # site 2: labels + images (needs site 1 output)
python crawler/clinicaltrials.py                 # site 3: trials (JavaScript app)
python ingest/ingest.py                          # HDFS -> MongoDB + MySQL
