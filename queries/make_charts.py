"""Draws a few charts from the MySQL database into charts/.

Run from the repo root:
  sudo docker compose run --rm -e MYSQL_HOST=100.125.49.56 crawler \
      sh -c "pip install -q matplotlib && python queries/make_charts.py"
"""
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymysql

OUT = Path("charts")
OUT.mkdir(exist_ok=True)

conn = pymysql.connect(
    host=os.environ.get("MYSQL_HOST", "localhost"),
    user=os.environ.get("MYSQL_USER", "med"),
    password=os.environ.get("MYSQL_PASSWORD", "123"),
    database=os.environ.get("MYSQL_DATABASE", "medshortage"),
)


def rows(sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=150)
    plt.close(fig)
    print("saved", OUT / name)


# 1. new shortage reports per month + running total (Q5)
data = rows("""
    SELECT DATE_FORMAT(start_date, '%Y-%m') AS month, COUNT(*)
    FROM shortages WHERE start_date IS NOT NULL
    GROUP BY month ORDER BY month""")
months = [r[0] for r in data]
counts = [r[1] for r in data]
running = [sum(counts[:i + 1]) for i in range(len(counts))]

fig, ax = plt.subplots(figsize=(11, 4.5))
ax.bar(months, counts, color="#4c72b0", label="new reports")
ax.set_ylabel("new shortage reports")
ax2 = ax.twinx()
ax2.plot(months, running, color="#dd8452", linewidth=2, label="running total")
ax2.set_ylabel("running total")
ax.set_xticks(range(0, len(months), 3))
ax.set_xticklabels(months[::3], rotation=45, ha="right")
ax.set_title("BfArM drug shortage reports per month (by shortage start date)")
fig.legend(loc="upper left", bbox_to_anchor=(0.07, 0.9))
save(fig, "1_shortages_per_month.png")

# 2. ongoing shortages per ATC group (Q1)
data = rows("""
    SELECT LEFT(p.atc_code, 3) AS grp, COUNT(*),
           SUM(CASE WHEN s.hospital_relevant THEN 1 ELSE 0 END)
    FROM shortages s JOIN drug_products p ON p.product_id = s.product_id
    WHERE s.start_date <= CURDATE()
      AND (s.end_date IS NULL OR s.end_date >= CURDATE())
      AND p.atc_code IS NOT NULL
    GROUP BY grp ORDER BY 2 DESC LIMIT 10""")
groups = [r[0] for r in data][::-1]
total = [r[1] for r in data][::-1]
hosp = [int(r[2]) for r in data][::-1]

fig, ax = plt.subplots(figsize=(8, 5))
ax.barh(groups, total, color="#4c72b0", label="all ongoing")
ax.barh(groups, hosp, color="#c44e52", label="hospital-relevant")
ax.set_xlabel("ongoing shortages")
ax.set_title("Top 10 ATC groups with ongoing shortages")
ax.legend()
save(fig, "2_shortages_by_atc_group.png")

# 3. reason vs expected duration (Q6)
data = rows("""
    SELECT COALESCE(reason, 'unknown'), COUNT(*),
           AVG(DATEDIFF(end_date, start_date))
    FROM shortages WHERE end_date >= start_date
    GROUP BY 1 ORDER BY 3 DESC""")
reasons = [r[0] for r in data]
avg_days = [float(r[2]) for r in data]

fig, ax = plt.subplots(figsize=(7, 4))
bars = ax.bar(reasons, avg_days, color="#55a868")
for b, r in zip(bars, data):
    ax.text(b.get_x() + b.get_width() / 2, b.get_height(), f"n={r[1]}",
            ha="center", va="bottom")
ax.set_ylabel("average expected duration (days)")
ax.set_title("Shortage reason vs. expected duration")
save(fig, "3_reason_vs_duration.png")

# 4. records per source (Q9)
data = rows("""
    SELECT 'BfArM shortages', COUNT(*) FROM shortages
    UNION ALL SELECT 'ClinicalTrials trials', COUNT(*) FROM clinical_trials
    UNION ALL SELECT 'DailyMed labels', COUNT(*) FROM drug_labels
    UNION ALL SELECT 'DailyMed images', COUNT(*) FROM media""")

fig, ax = plt.subplots(figsize=(7, 4))
bars = ax.bar([r[0] for r in data], [r[1] for r in data], color="#8172b2")
ax.bar_label(bars)
ax.set_ylabel("rows in MySQL")
ax.set_title("Records ingested per source")
plt.setp(ax.get_xticklabels(), rotation=15, ha="right")
save(fig, "4_records_per_source.png")

conn.close()
