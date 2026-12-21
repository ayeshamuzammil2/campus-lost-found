-- Deadlock demo (Week 7). Two windows A and B, items 1 and 2 must exist.
-- A:  BEGIN;  SELECT * FROM items WHERE item_id = 1 FOR UPDATE;
-- B:  BEGIN;  SELECT * FROM items WHERE item_id = 2 FOR UPDATE;
-- A:  SELECT * FROM items WHERE item_id = 2 FOR UPDATE;   -- waits for B
-- B:  SELECT * FROM items WHERE item_id = 1 FOR UPDATE;   -- DEADLOCK: PostgreSQL aborts one transaction
-- Fix: always lock rows in the same order (lowest item_id first). The application does this by
-- locking one item per claim, and sp_approve_claim locks claim first, then item, in every code path.
-- Inspect current locks:
SELECT locktype, relation::regclass, mode, granted, pid FROM pg_locks WHERE relation = 'items'::regclass;
