-- =====================================================================
-- CampusFinder: 03_functions.sql
-- Scalar functions, table-returning functions and the matching engine.
-- =====================================================================

-- Cosine similarity between two vectors (1 = identical direction).
-- pgvector's <=> operator returns cosine DISTANCE, so similarity = 1 - distance.
CREATE OR REPLACE FUNCTION fn_cosine_sim(a vector, b vector)
RETURNS double precision
LANGUAGE sql IMMUTABLE AS
$$ SELECT CASE WHEN a IS NULL OR b IS NULL THEN NULL ELSE 1 - (a <=> b) END $$;

-- Rescales a raw similarity from [low, high] to a 0..1 confidence.
CREATE OR REPLACE FUNCTION fn_calibrate(p_raw double precision, p_low double precision, p_high double precision)
RETURNS double precision
LANGUAGE sql IMMUTABLE AS
$$ SELECT CASE WHEN p_raw IS NULL THEN NULL
               ELSE LEAST(1.0, GREATEST(0.0, (p_raw - p_low) / NULLIF(p_high - p_low, 0))) END $$;

-- Scores a pair of items. Three kinds of evidence are combined:
--   image : photo vs photo          (image <-> image)
--   text  : description vs description (text <-> text)
--   cross : photo vs description of the other item (image <-> text)
-- The strongest evidence wins and is reported as the match basis.
CREATE OR REPLACE FUNCTION fn_pair_score(a items, b items)
RETURNS TABLE (score double precision, basis text)
LANGUAGE plpgsql STABLE AS
$$
DECLARE
    s   settings%ROWTYPE;
    img double precision;
    txt double precision;
    crs double precision;
BEGIN
    SELECT * INTO s FROM settings WHERE id = 1;
    img := fn_calibrate(fn_cosine_sim(a.image_embedding, b.image_embedding), s.img_floor, 1.0);
    txt := fn_calibrate(fn_cosine_sim(a.desc_embedding,  b.desc_embedding),  s.txt_floor, 1.0);
    crs := fn_calibrate(GREATEST(fn_cosine_sim(a.image_embedding, b.desc_embedding),
                                 fn_cosine_sim(b.image_embedding, a.desc_embedding)),
                        s.cross_low, s.cross_high);
    score := GREATEST(COALESCE(img, 0), COALESCE(txt, 0), COALESCE(crs, 0));
    basis := CASE
               WHEN img IS NOT NULL AND img >= COALESCE(txt, 0) AND img >= COALESCE(crs, 0) THEN 'image'
               WHEN COALESCE(txt, 0) >= COALESCE(crs, 0) THEN 'text'
               ELSE 'cross'
             END;
    RETURN NEXT;
END;
$$;

-- Finds the best opposite-type open items for one item and stores them in matches.
-- Returns how many NEW matches were created. Used by the trigger and by re-matching.
CREATE OR REPLACE FUNCTION fn_match_item(p_item_id integer)
RETURNS integer
LANGUAGE plpgsql AS
$$
DECLARE
    a     items%ROWTYPE;
    v_thr double precision;
    v_cnt integer;
BEGIN
    SELECT * INTO a FROM items WHERE item_id = p_item_id;
    IF NOT FOUND THEN
        RETURN 0;
    END IF;
    SELECT match_threshold INTO v_thr FROM settings WHERE id = 1;

    WITH ins AS (
        INSERT INTO matches (lost_item_id, found_item_id, score, match_basis)
        SELECT CASE WHEN a.item_type = 'lost'  THEN a.item_id ELSE o.item_id END,
               CASE WHEN a.item_type = 'found' THEN a.item_id ELSE o.item_id END,
               ps.score, ps.basis
        FROM items o
        CROSS JOIN LATERAL fn_pair_score(a, o) ps
        WHERE o.item_type <> a.item_type
          AND o.status = 'open'
          AND o.reporter_id <> a.reporter_id
          AND ps.score >= v_thr
        ORDER BY ps.score DESC
        LIMIT 5
        ON CONFLICT (lost_item_id, found_item_id) DO NOTHING
        RETURNING 1
    )
    SELECT count(*) INTO v_cnt FROM ins;
    RETURN v_cnt;
END;
$$;

-- Hybrid vector search = SQL filters + vector similarity.
-- Stage 1 (candidates): up to p_candidates nearest rows per vector column, fetched with
--                       "ORDER BY embedding <=> query LIMIT n" so the HNSW indexes can be used.
-- Stage 2 (re-rank)   : exact calibrated scores on those candidates, then the final top-K.
-- A text query and/or an image query can be supplied; both are averaged when both exist.
CREATE OR REPLACE FUNCTION fn_hybrid_search(
    p_text_vec   vector,
    p_image_vec  vector,
    p_type       text    DEFAULT 'any',
    p_category   integer DEFAULT NULL,
    p_location   integer DEFAULT NULL,
    p_from       date    DEFAULT NULL,
    p_to         date    DEFAULT NULL,
    p_limit      integer DEFAULT 12,
    p_candidates integer DEFAULT 60)
RETURNS TABLE (item_id integer, score double precision, basis text)
LANGUAGE plpgsql AS
$$
#variable_conflict use_column
BEGIN
    PERFORM set_config('hnsw.ef_search', '100', true);   -- wider index search (transaction-local)

    RETURN QUERY
    WITH cand AS (
        (SELECT i.item_id FROM items i
          WHERE p_text_vec IS NOT NULL AND i.image_embedding IS NOT NULL
            AND i.status = 'open' AND (p_type = 'any' OR i.item_type = p_type)
            AND (p_category IS NULL OR i.category_id = p_category)
            AND (p_location IS NULL OR i.location_id = p_location)
            AND (p_from IS NULL OR i.event_date >= p_from) AND (p_to IS NULL OR i.event_date <= p_to)
          ORDER BY i.image_embedding <=> p_text_vec LIMIT p_candidates)
        UNION
        (SELECT i.item_id FROM items i
          WHERE p_text_vec IS NOT NULL
            AND i.status = 'open' AND (p_type = 'any' OR i.item_type = p_type)
            AND (p_category IS NULL OR i.category_id = p_category)
            AND (p_location IS NULL OR i.location_id = p_location)
            AND (p_from IS NULL OR i.event_date >= p_from) AND (p_to IS NULL OR i.event_date <= p_to)
          ORDER BY i.desc_embedding <=> p_text_vec LIMIT p_candidates)
        UNION
        (SELECT i.item_id FROM items i
          WHERE p_image_vec IS NOT NULL AND i.image_embedding IS NOT NULL
            AND i.status = 'open' AND (p_type = 'any' OR i.item_type = p_type)
            AND (p_category IS NULL OR i.category_id = p_category)
            AND (p_location IS NULL OR i.location_id = p_location)
            AND (p_from IS NULL OR i.event_date >= p_from) AND (p_to IS NULL OR i.event_date <= p_to)
          ORDER BY i.image_embedding <=> p_image_vec LIMIT p_candidates)
        UNION
        (SELECT i.item_id FROM items i
          WHERE p_image_vec IS NOT NULL
            AND i.status = 'open' AND (p_type = 'any' OR i.item_type = p_type)
            AND (p_category IS NULL OR i.category_id = p_category)
            AND (p_location IS NULL OR i.location_id = p_location)
            AND (p_from IS NULL OR i.event_date >= p_from) AND (p_to IS NULL OR i.event_date <= p_to)
          ORDER BY i.desc_embedding <=> p_image_vec LIMIT p_candidates)
    ),
    comp AS (
        SELECT i.item_id,
               fn_calibrate(fn_cosine_sim(i.desc_embedding,  p_text_vec),  st.txt_floor, 1.0)            AS t_t,
               fn_calibrate(fn_cosine_sim(i.image_embedding, p_text_vec),  st.cross_low, st.cross_high)  AS t_c,
               fn_calibrate(fn_cosine_sim(i.image_embedding, p_image_vec), st.img_floor, 1.0)            AS i_i,
               fn_calibrate(fn_cosine_sim(i.desc_embedding,  p_image_vec), st.cross_low, st.cross_high)  AS i_c
        FROM cand c
        JOIN items i ON i.item_id = c.item_id
        CROSS JOIN settings st
        WHERE st.id = 1
    ),
    parts AS (
        SELECT comp.*,
               GREATEST(t_t, t_c) AS text_part,
               GREATEST(i_i, i_c) AS image_part
        FROM comp
    ),
    final AS (
        SELECT p.item_id,
               (COALESCE(p.text_part, 0) + COALESCE(p.image_part, 0))
                   / NULLIF((p.text_part IS NOT NULL)::int + (p.image_part IS NOT NULL)::int, 0) AS score,
               (SELECT v.b FROM (VALUES ('text', p.t_t), ('cross', p.t_c), ('image', p.i_i), ('cross', p.i_c)) v(b, x)
                 ORDER BY v.x DESC NULLS LAST LIMIT 1) AS basis
        FROM parts p
    )
    SELECT f.item_id, f.score, f.basis
    FROM final f
    CROSS JOIN settings st
    WHERE st.id = 1 AND f.score >= st.min_search_score
    ORDER BY f.score DESC, f.item_id
    LIMIT p_limit;
END;
$$;

-- Per-user dashboard numbers in a single call.
CREATE OR REPLACE FUNCTION fn_user_stats(p_user_id integer)
RETURNS TABLE (lost_count bigint, found_count bigint, match_count bigint,
               pending_claims bigint, returned_count bigint)
LANGUAGE sql STABLE AS
$$
    SELECT
      (SELECT count(*) FROM items WHERE reporter_id = p_user_id AND item_type = 'lost'),
      (SELECT count(*) FROM items WHERE reporter_id = p_user_id AND item_type = 'found'),
      (SELECT count(*) FROM matches m
         JOIN items l ON l.item_id = m.lost_item_id
         JOIN items f ON f.item_id = m.found_item_id
        WHERE l.status = 'open' AND f.status IN ('open', 'claim_pending')
          AND (l.reporter_id = p_user_id OR f.reporter_id = p_user_id)),
      (SELECT count(*) FROM claims WHERE claimant_id = p_user_id AND status = 'pending'),
      (SELECT count(*) FROM items WHERE reporter_id = p_user_id AND status = 'returned');
$$;

-- Dynamic SQL (Week 5): the view name is chosen at run time, but only from a whitelist.
-- format('%I') quotes the identifier safely and USING passes the limit as a bound parameter.
CREATE OR REPLACE FUNCTION fn_dynamic_report(p_view text, p_limit integer DEFAULT 50)
RETURNS SETOF jsonb
LANGUAGE plpgsql AS
$$
BEGIN
    IF p_view NOT IN ('v_open_items', 'v_match_overview', 'v_claim_overview', 'mv_daily_stats', 'mv_category_stats') THEN
        RAISE EXCEPTION 'Report "%" is not available.', p_view;
    END IF;
    IF p_limit IS NULL OR p_limit < 1 OR p_limit > 500 THEN
        RAISE EXCEPTION 'Row limit must be between 1 and 500.';
    END IF;
    RETURN QUERY EXECUTE format('SELECT to_jsonb(t) FROM %I t LIMIT $1', p_view) USING p_limit;
END;
$$;
