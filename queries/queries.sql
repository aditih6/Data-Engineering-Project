-- 9 business questions on the crawled data (MySQL / MySQL Workbench).
-- Run all:  mysql -u med -p medshortage < queries/queries.sql
-- Or open this file in Workbench and run each block (Ctrl+Enter) one at a time.

-- === Q1. Which therapeutic areas have the most shortages ongoing right now? ===
SELECT LEFT(p.atc_code, 3)                                     AS atc_group,
       COUNT(*)                                                AS ongoing_shortages,
       SUM(CASE WHEN s.hospital_relevant THEN 1 ELSE 0 END)    AS hospital_relevant
FROM shortages s JOIN drug_products p ON p.product_id = s.product_id
WHERE s.start_date <= CURDATE()
  AND (s.end_date IS NULL OR s.end_date >= CURDATE())
  AND p.atc_code IS NOT NULL
GROUP BY atc_group ORDER BY ongoing_shortages DESC LIMIT 10;

-- === Q2. Critical list: hospital-relevant shortages caused by production problems, longest first ===
SELECT p.name AS product, p.pzn, s.reason, s.start_date, s.end_date,
       DATEDIFF(s.end_date, s.start_date) AS expected_days
FROM shortages s JOIN drug_products p ON p.product_id = s.product_id
WHERE s.hospital_relevant
  AND s.reason LIKE '%produktion%'
  AND s.end_date >= CURDATE()
ORDER BY expected_days DESC LIMIT 10;

-- === Q3. Supply risk: ingredients in shortage with the fewest manufacturers on the US market ===
SELECT i.name                                AS ingredient,
       COUNT(DISTINCT pi.product_id)         AS german_products_short,
       COUNT(DISTINCT l.packager)            AS us_packagers_found
FROM active_ingredients i
JOIN product_ingredients pi ON pi.ingredient_id = i.ingredient_id
LEFT JOIN drug_labels l ON l.ingredient_id = i.ingredient_id
GROUP BY i.name
HAVING COUNT(DISTINCT pi.product_id) >= 2
ORDER BY us_packagers_found ASC, german_products_short DESC LIMIT 10;

-- === Q4. Which drugs in shortage are being tested in clinical trials that are still active? ===
SELECT i.name AS ingredient,
       COUNT(DISTINCT t.trial_id)              AS active_trials,
       GROUP_CONCAT(DISTINCT t.sponsor SEPARATOR '; ') AS sponsors
FROM trial_ingredients ti
JOIN clinical_trials t ON t.trial_id = ti.trial_id
JOIN active_ingredients i ON i.ingredient_id = ti.ingredient_id
WHERE t.status IN ('RECRUITING', 'NOT_YET_RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION')
  AND EXISTS (SELECT 1 FROM product_ingredients pi WHERE pi.ingredient_id = i.ingredient_id)
GROUP BY i.name ORDER BY active_trials DESC LIMIT 10;

-- === Q5. Is the situation getting worse? New shortages per month + running total ===
SELECT DATE_FORMAT(start_date, '%Y-%m')                              AS month,
       COUNT(*)                                                      AS new_shortages,
       SUM(COUNT(*)) OVER (ORDER BY DATE_FORMAT(start_date, '%Y-%m')) AS running_total
FROM shortages WHERE start_date IS NOT NULL
GROUP BY month ORDER BY month;

-- === Q6. Which reasons cause the longest shortages, and do they hit hospitals? ===
SELECT COALESCE(reason, 'unknown')                      AS reason,
       COUNT(*)                                         AS reports,
       ROUND(AVG(DATEDIFF(end_date, start_date)), 1)    AS avg_expected_days,
       ROUND(100.0 * AVG(hospital_relevant), 1)         AS pct_hospital_relevant
FROM shortages
WHERE end_date >= start_date
GROUP BY reason ORDER BY avg_expected_days DESC;

-- === Q7. Media coverage: for which ingredients in shortage do we hold label images in HDFS? ===
SELECT i.name                                      AS ingredient,
       COUNT(DISTINCT l.label_id)                  AS labels,
       COUNT(m.media_id)                           AS images,
       COALESCE(SUM(m.size_bytes), 0)              AS image_storage_bytes,
       MIN(m.hdfs_path)                            AS example_hdfs_path
FROM active_ingredients i
JOIN drug_labels l ON l.ingredient_id = i.ingredient_id
LEFT JOIN media m ON m.label_id = l.label_id
GROUP BY i.name ORDER BY images DESC LIMIT 10;

-- === Q8. Largest active clinical trials studying an ingredient currently in shortage ===
SELECT i.name                                           AS ingredient,
       t.title,
       t.sponsor,
       t.enrollment,
       JSON_UNQUOTE(JSON_EXTRACT(t.phases, '$[0]'))      AS phase
FROM clinical_trials t
JOIN trial_ingredients ti ON ti.trial_id = t.trial_id
JOIN active_ingredients i ON i.ingredient_id = ti.ingredient_id
WHERE t.status IN ('RECRUITING', 'NOT_YET_RECRUITING', 'ACTIVE_NOT_RECRUITING', 'ENROLLING_BY_INVITATION')
  AND t.enrollment IS NOT NULL
ORDER BY t.enrollment DESC LIMIT 10;

-- === Q9. Data freshness & coverage: how much data have we ingested from each source, and when? ===
SELECT src.name                                                                  AS source,
       src.last_ingest,
       CASE src.name
           WHEN 'bfarm'          THEN (SELECT COUNT(*) FROM shortages)
           WHEN 'dailymed'       THEN (SELECT COUNT(*) FROM drug_labels)
           WHEN 'clinicaltrials' THEN (SELECT COUNT(*) FROM clinical_trials)
       END                                                                       AS records_ingested
FROM sources src
ORDER BY records_ingested DESC;
