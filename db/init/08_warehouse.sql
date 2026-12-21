-- =====================================================================
-- CampusFinder: 08_warehouse.sql
-- Mini data warehouse (Week 12): star schema + ETL procedure.
-- Fact table = measurable events; dimension tables = who/where/when.
-- =====================================================================
CREATE TABLE IF NOT EXISTS dim_date (
    date_id    INT PRIMARY KEY,           -- yyyymmdd
    full_date  DATE NOT NULL UNIQUE,
    day_num    INT NOT NULL,
    month_num  INT NOT NULL,
    month_name TEXT NOT NULL,
    quarter    INT NOT NULL,
    year_num   INT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_category (
    category_key  INT PRIMARY KEY,
    category_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_location (
    location_key  INT PRIMARY KEY,
    location_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_item_event (
    fact_id        SERIAL PRIMARY KEY,
    item_id        INT NOT NULL,
    date_id        INT NOT NULL REFERENCES dim_date (date_id),
    category_key   INT REFERENCES dim_category (category_key),
    location_key   INT REFERENCES dim_location (location_key),
    item_type      TEXT NOT NULL,
    final_status   TEXT NOT NULL,
    items_reported INT NOT NULL DEFAULT 1,
    was_matched    INT NOT NULL DEFAULT 0,
    was_returned   INT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_item_event (date_id);

-- ETL (Extract - Transform - Load): reads the operational tables, cleans / standardises
-- names, derives date parts, and rebuilds the warehouse tables.
CREATE OR REPLACE PROCEDURE sp_run_etl(OUT p_rows integer)
LANGUAGE plpgsql AS
$$
BEGIN
    -- Load dimensions (Transform: trim and standardise names).
    INSERT INTO dim_category (category_key, category_name)
    SELECT category_id, initcap(btrim(name)) FROM categories
    ON CONFLICT (category_key) DO UPDATE SET category_name = EXCLUDED.category_name;

    INSERT INTO dim_location (location_key, location_name)
    SELECT location_id, initcap(btrim(name)) FROM locations
    ON CONFLICT (location_key) DO UPDATE SET location_name = EXCLUDED.location_name;

    INSERT INTO dim_date (date_id, full_date, day_num, month_num, month_name, quarter, year_num)
    SELECT DISTINCT to_char(d, 'YYYYMMDD')::int, d, extract(day FROM d)::int, extract(month FROM d)::int,
           to_char(d, 'FMMonth'), extract(quarter FROM d)::int, extract(year FROM d)::int
    FROM (SELECT event_date AS d FROM items) x
    ON CONFLICT (date_id) DO NOTHING;

    -- Load facts (full refresh).
    TRUNCATE fact_item_event RESTART IDENTITY;
    INSERT INTO fact_item_event (item_id, date_id, category_key, location_key, item_type,
                                 final_status, was_matched, was_returned)
    SELECT i.item_id, to_char(i.event_date, 'YYYYMMDD')::int, i.category_id, i.location_id,
           i.item_type, i.status,
           CASE WHEN EXISTS (SELECT 1 FROM matches m WHERE m.lost_item_id = i.item_id OR m.found_item_id = i.item_id)
                THEN 1 ELSE 0 END,
           CASE WHEN i.status = 'returned' THEN 1 ELSE 0 END
    FROM items i;

    GET DIAGNOSTICS p_rows = ROW_COUNT;
END;
$$;
