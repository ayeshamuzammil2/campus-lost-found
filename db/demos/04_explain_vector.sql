-- Vector index demo (Weeks 2 and pgvector). Run after loading many rows (see scripts/benchmark_search.py).
\timing on
-- 1) Without the index (forces a sequential scan + sort over every vector):
SET enable_indexscan = off; SET enable_bitmapscan = off;
EXPLAIN ANALYZE SELECT item_id FROM items WHERE status = 'open'
ORDER BY image_embedding <=> (SELECT image_embedding FROM items WHERE image_embedding IS NOT NULL LIMIT 1) LIMIT 10;
RESET enable_indexscan; RESET enable_bitmapscan;
-- 2) With the HNSW index (approximate nearest neighbour):
SET enable_seqscan = off;
EXPLAIN ANALYZE SELECT item_id FROM items WHERE status = 'open'
ORDER BY image_embedding <=> (SELECT image_embedding FROM items WHERE image_embedding IS NOT NULL LIMIT 1) LIMIT 10;
RESET enable_seqscan;
-- Wider index search = better recall, slower:  SET hnsw.ef_search = 100;
