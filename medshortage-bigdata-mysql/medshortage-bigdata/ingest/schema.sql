-- MySQL schema, 9 tables. Gets loaded automatically the first time the mysql
-- container starts (mounted into docker-entrypoint-initdb.d).
--
-- How the 3 sources connect:
--  sources ─┬─< shortages >── drug_products ─< product_ingredients >─┐
--           ├─< drug_labels ─< media                                 ├── active_ingredients
--           └─< clinical_trials ─< trial_ingredients >───────────────┘
--  drug_labels >── active_ingredients
--
-- phases / conditions / interventions are stored as JSON columns since they're
-- variable-length lists (MySQL has no array type).

CREATE TABLE IF NOT EXISTS sources (
    source_id   INT AUTO_INCREMENT PRIMARY KEY,
    name        VARCHAR(50) UNIQUE NOT NULL,      -- bfarm | dailymed | clinicaltrials
    base_url    TEXT NOT NULL,
    last_ingest TIMESTAMP NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS active_ingredients (
    ingredient_id INT AUTO_INCREMENT PRIMARY KEY,
    name          VARCHAR(255) UNIQUE NOT NULL    -- lower-case, e.g. 'amoxicillin'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS drug_products (        -- German products (BfArM)
    product_id INT AUTO_INCREMENT PRIMARY KEY,
    pzn        VARCHAR(50) UNIQUE NOT NULL,       -- Pharmazentralnummer
    name       TEXT,
    atc_code   VARCHAR(20)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS product_ingredients (
    product_id    INT NOT NULL,
    ingredient_id INT NOT NULL,
    PRIMARY KEY (product_id, ingredient_id),
    FOREIGN KEY (product_id) REFERENCES drug_products (product_id) ON DELETE CASCADE,
    FOREIGN KEY (ingredient_id) REFERENCES active_ingredients (ingredient_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS shortages (
    shortage_id       INT AUTO_INCREMENT PRIMARY KEY,
    product_id        INT NOT NULL,
    source_id         INT NOT NULL,
    enr               VARCHAR(100),                -- BfArM report number
    report_type       VARCHAR(100),                -- Erstmeldung / Änderungsmeldung ...
    start_date        DATE,
    end_date          DATE,                        -- expected end
    last_report_date  DATE,
    reason            TEXT,
    hospital_relevant BOOLEAN,
    UNIQUE KEY uq_product_enr (product_id, enr),
    FOREIGN KEY (product_id) REFERENCES drug_products (product_id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES sources (source_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS drug_labels (           -- US labels (DailyMed)
    label_id      INT AUTO_INCREMENT PRIMARY KEY,
    setid         VARCHAR(100) UNIQUE NOT NULL,
    source_id     INT NOT NULL,
    ingredient_id INT,
    title         TEXT,
    packager      TEXT,
    category      TEXT,
    updated_on    DATE,
    url           TEXT,
    FOREIGN KEY (source_id) REFERENCES sources (source_id),
    FOREIGN KEY (ingredient_id) REFERENCES active_ingredients (ingredient_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS media (                 -- images stored in HDFS
    media_id     INT AUTO_INCREMENT PRIMARY KEY,
    label_id     INT NOT NULL,
    url          VARCHAR(767) UNIQUE NOT NULL,
    hdfs_path    TEXT NOT NULL,
    content_type VARCHAR(100),
    size_bytes   BIGINT,
    sha256       CHAR(64),
    FOREIGN KEY (label_id) REFERENCES drug_labels (label_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS clinical_trials (
    trial_id      INT AUTO_INCREMENT PRIMARY KEY,
    nct_id        VARCHAR(20) UNIQUE NOT NULL,
    source_id     INT NOT NULL,
    title         TEXT,
    status        VARCHAR(50),                     -- RECRUITING, COMPLETED, ...
    phases        JSON,
    sponsor       TEXT,
    start_date    DATE,
    enrollment    INT,
    conditions    JSON,
    interventions JSON,
    url           TEXT,
    FOREIGN KEY (source_id) REFERENCES sources (source_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS trial_ingredients (     -- filled in Python by matching intervention names
    trial_id      INT NOT NULL,
    ingredient_id INT NOT NULL,
    PRIMARY KEY (trial_id, ingredient_id),
    FOREIGN KEY (trial_id) REFERENCES clinical_trials (trial_id) ON DELETE CASCADE,
    FOREIGN KEY (ingredient_id) REFERENCES active_ingredients (ingredient_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX shortages_dates ON shortages (start_date, end_date);
CREATE INDEX products_atc ON drug_products (atc_code);
