-- =====================================================================
-- CampusFinder: 01_schema.sql
-- Tables, constraints and the pgvector extension. Safe to re-run.
-- =====================================================================
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS users (
    user_id         SERIAL PRIMARY KEY,
    full_name       VARCHAR(60)  NOT NULL CHECK (char_length(btrim(full_name)) >= 2),
    email           VARCHAR(120) NOT NULL,
    password_hash   TEXT         NOT NULL,
    phone           VARCHAR(15),
    role            VARCHAR(10)  NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    failed_attempts INT          NOT NULL DEFAULT 0,
    locked_until    TIMESTAMPTZ,
    last_login      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email ON users (lower(email));

CREATE TABLE IF NOT EXISTS categories (
    category_id SERIAL PRIMARY KEY,
    name        VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS locations (
    location_id SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL UNIQUE
);

-- One table for both lost and found reports. Two 512-dimension CLIP vectors:
--   desc_embedding  = embedding of the text description (always present)
--   image_embedding = embedding of the photo (optional)
-- CLIP maps text and images into the SAME vector space, so they can be compared.
CREATE TABLE IF NOT EXISTS items (
    item_id         SERIAL PRIMARY KEY,
    item_type       VARCHAR(5)   NOT NULL CHECK (item_type IN ('lost', 'found')),
    reporter_id     INT          NOT NULL REFERENCES users (user_id),
    category_id     INT          REFERENCES categories (category_id),
    location_id     INT          REFERENCES locations (location_id),
    title           VARCHAR(120) NOT NULL CHECK (char_length(btrim(title)) >= 3),
    description     TEXT         NOT NULL CHECK (char_length(btrim(description)) >= 10),
    attributes      JSONB        NOT NULL DEFAULT '{}'::jsonb,
    image_path      TEXT,
    desc_embedding  vector(512)  NOT NULL,
    image_embedding vector(512),
    status          VARCHAR(15)  NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'claim_pending', 'returned', 'expired', 'closed')),
    event_date      DATE         NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS matches (
    match_id      SERIAL PRIMARY KEY,
    lost_item_id  INT NOT NULL REFERENCES items (item_id) ON DELETE CASCADE,
    found_item_id INT NOT NULL REFERENCES items (item_id) ON DELETE CASCADE,
    score         DOUBLE PRECISION NOT NULL CHECK (score BETWEEN 0 AND 1),
    match_basis   VARCHAR(10) NOT NULL CHECK (match_basis IN ('image', 'text', 'cross')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_match_pair UNIQUE (lost_item_id, found_item_id),
    CONSTRAINT chk_match_distinct CHECK (lost_item_id <> found_item_id)
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id    SERIAL PRIMARY KEY,
    item_id     INT  NOT NULL REFERENCES items (item_id),
    claimant_id INT  NOT NULL REFERENCES users (user_id),
    proof_text  TEXT NOT NULL CHECK (char_length(btrim(proof_text)) >= 10),
    status      VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by INT  REFERENCES users (user_id),
    review_note TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id SERIAL PRIMARY KEY,
    user_id    INT  NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    kind       VARCHAR(10) NOT NULL DEFAULT 'system' CHECK (kind IN ('match', 'claim', 'system')),
    title      VARCHAR(120) NOT NULL,
    message    TEXT NOT NULL,
    link       TEXT,
    is_read    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id   BIGSERIAL PRIMARY KEY,
    table_name TEXT NOT NULL,
    record_id  INT,
    action     TEXT NOT NULL,
    old_data   JSONB,
    new_data   JSONB,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Single-row configuration table: thresholds are tunable without code changes.
-- CLIP cosine similarities live in different ranges per modality, so raw values
-- are rescaled to a 0-100% confidence using these floors (see fn_pair_score).
CREATE TABLE IF NOT EXISTS settings (
    id               INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    match_threshold  DOUBLE PRECISION NOT NULL DEFAULT 0.60 CHECK (match_threshold BETWEEN 0.05 AND 0.99),
    min_search_score DOUBLE PRECISION NOT NULL DEFAULT 0.25 CHECK (min_search_score BETWEEN 0 AND 0.99),
    img_floor        DOUBLE PRECISION NOT NULL DEFAULT 0.50 CHECK (img_floor BETWEEN 0 AND 0.95),
    txt_floor        DOUBLE PRECISION NOT NULL DEFAULT 0.70 CHECK (txt_floor BETWEEN 0 AND 0.95),
    cross_low        DOUBLE PRECISION NOT NULL DEFAULT 0.15 CHECK (cross_low BETWEEN 0 AND 0.9),
    cross_high       DOUBLE PRECISION NOT NULL DEFAULT 0.35 CHECK (cross_high BETWEEN 0.05 AND 1),
    expire_days      INT NOT NULL DEFAULT 90 CHECK (expire_days BETWEEN 7 AND 730),
    CONSTRAINT chk_cross_range CHECK (cross_high > cross_low)
);
