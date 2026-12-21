-- =====================================================================
-- CampusFinder: 02_indexes.sql
-- HNSW vector indexes (pgvector) plus ordinary B-tree / GIN indexes.
-- vector_cosine_ops matches the cosine-distance operator (<=>) used in queries.
-- =====================================================================
-- Partial indexes: only OPEN items are ever searched, so only they are indexed.
-- This keeps the index small and lets filtered searches (status = 'open') use it.
CREATE INDEX IF NOT EXISTS idx_items_img_hnsw
    ON items USING hnsw (image_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)
    WHERE status = 'open';
CREATE INDEX IF NOT EXISTS idx_items_desc_hnsw
    ON items USING hnsw (desc_embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)
    WHERE status = 'open';

CREATE INDEX IF NOT EXISTS idx_items_type_status ON items (item_type, status);
CREATE INDEX IF NOT EXISTS idx_items_reporter    ON items (reporter_id);
CREATE INDEX IF NOT EXISTS idx_items_created     ON items (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_attrs       ON items USING gin (attributes);

CREATE INDEX IF NOT EXISTS idx_matches_lost  ON matches (lost_item_id);
CREATE INDEX IF NOT EXISTS idx_matches_found ON matches (found_item_id);

CREATE INDEX IF NOT EXISTS idx_claims_item     ON claims (item_id);
CREATE INDEX IF NOT EXISTS idx_claims_claimant ON claims (claimant_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_claim_one_pending
    ON claims (item_id, claimant_id) WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications (user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log (changed_at DESC);
