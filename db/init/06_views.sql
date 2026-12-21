-- =====================================================================
-- CampusFinder: 06_views.sql
-- Plain views (always current) and materialized views (stored, refreshed on demand).
-- Views never expose embeddings or password hashes.
-- =====================================================================
CREATE OR REPLACE VIEW v_items_detail AS
SELECT i.item_id, i.item_type, i.reporter_id, u.full_name AS reporter_name,
       i.category_id, c.name AS category_name, i.location_id, l.name AS location_name,
       i.title, i.description, i.attributes, i.image_path, i.status, i.event_date,
       i.created_at, (i.image_embedding IS NOT NULL) AS has_image
FROM items i
JOIN users u ON u.user_id = i.reporter_id
LEFT JOIN categories c ON c.category_id = i.category_id
LEFT JOIN locations  l ON l.location_id = i.location_id;

CREATE OR REPLACE VIEW v_open_items AS
SELECT * FROM v_items_detail WHERE status = 'open';

CREATE OR REPLACE VIEW v_match_overview AS
SELECT m.match_id, m.score, m.match_basis, m.created_at,
       l.item_id AS lost_item_id,  l.title AS lost_title,  l.reporter_id AS lost_reporter_id,  l.status AS lost_status,
       f.item_id AS found_item_id, f.title AS found_title, f.reporter_id AS found_reporter_id, f.status AS found_status
FROM matches m
JOIN items l ON l.item_id = m.lost_item_id
JOIN items f ON f.item_id = m.found_item_id;

CREATE OR REPLACE VIEW v_claim_overview AS
SELECT cl.claim_id, cl.status, cl.proof_text, cl.review_note, cl.created_at, cl.reviewed_at,
       cl.item_id, i.title AS item_title, i.image_path AS item_image,
       cl.claimant_id, cu.full_name AS claimant_name, cu.email AS claimant_email, cu.phone AS claimant_phone,
       cl.reviewed_by, ru.full_name AS reviewer_name
FROM claims cl
JOIN items i  ON i.item_id = cl.item_id
JOIN users cu ON cu.user_id = cl.claimant_id
LEFT JOIN users ru ON ru.user_id = cl.reviewed_by;

-- Materialized views store their result; they must be refreshed to see new data.
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_daily_stats AS
SELECT d::date AS day,
       (SELECT count(*) FROM items WHERE item_type = 'lost'  AND created_at::date = d::date) AS lost_reported,
       (SELECT count(*) FROM items WHERE item_type = 'found' AND created_at::date = d::date) AS found_reported,
       (SELECT count(*) FROM claims WHERE status = 'approved' AND reviewed_at::date = d::date) AS returned
FROM generate_series(current_date - 29, current_date, interval '1 day') AS d;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_category_stats AS
SELECT c.category_id, c.name AS category_name,
       count(i.item_id) FILTER (WHERE i.item_type = 'lost')  AS lost_count,
       count(i.item_id) FILTER (WHERE i.item_type = 'found') AS found_count,
       count(i.item_id) FILTER (WHERE i.status = 'returned') AS returned_count
FROM categories c
LEFT JOIN items i ON i.category_id = c.category_id
GROUP BY c.category_id, c.name;
