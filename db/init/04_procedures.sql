-- =====================================================================
-- CampusFinder: 04_procedures.sql
-- Stored procedures (PL/pgSQL). Each one is a single unit of work: the caller's
-- transaction commits or rolls back everything the procedure did (ACID).
-- =====================================================================

-- Small helper used by procedures and triggers.
CREATE OR REPLACE FUNCTION fn_notify(p_user integer, p_kind text, p_title text, p_message text, p_link text)
RETURNS void
LANGUAGE sql AS
$$ INSERT INTO notifications (user_id, kind, title, message, link) VALUES (p_user, p_kind, p_title, p_message, p_link) $$;

-- Report a lost or found item. Validation happens here (defence in depth, the app validates too).
-- The AFTER INSERT trigger on items then runs the vector matching automatically.
CREATE OR REPLACE PROCEDURE sp_report_item(
    IN  p_type            text,
    IN  p_reporter        integer,
    IN  p_category        integer,
    IN  p_location        integer,
    IN  p_title           text,
    IN  p_description     text,
    IN  p_attributes      jsonb,
    IN  p_image_path      text,
    IN  p_desc_embedding  vector,
    IN  p_image_embedding vector,
    IN  p_event_date      date,
    OUT p_item_id         integer,
    OUT p_match_count     integer)
LANGUAGE plpgsql AS
$$
BEGIN
    IF p_type NOT IN ('lost', 'found') THEN
        RAISE EXCEPTION 'Report type must be either lost or found.';
    END IF;
    IF char_length(btrim(coalesce(p_title, ''))) NOT BETWEEN 3 AND 120 THEN
        RAISE EXCEPTION 'Title must be between 3 and 120 characters.';
    END IF;
    IF char_length(btrim(coalesce(p_description, ''))) < 10 THEN
        RAISE EXCEPTION 'Description must be at least 10 characters.';
    END IF;
    IF p_event_date IS NULL OR p_event_date > CURRENT_DATE THEN
        RAISE EXCEPTION 'The date cannot be empty or in the future.';
    END IF;
    IF p_desc_embedding IS NULL THEN
        RAISE EXCEPTION 'A description embedding is required.';
    END IF;

    INSERT INTO items (item_type, reporter_id, category_id, location_id, title, description,
                       attributes, image_path, desc_embedding, image_embedding, event_date)
    VALUES (p_type, p_reporter, p_category, p_location, btrim(p_title), btrim(p_description),
            coalesce(p_attributes, '{}'::jsonb), p_image_path, p_desc_embedding, p_image_embedding, p_event_date)
    RETURNING item_id INTO p_item_id;

    -- The trigger has already created the matches; count them for the caller.
    SELECT count(*) INTO p_match_count
    FROM matches WHERE lost_item_id = p_item_id OR found_item_id = p_item_id;
END;
$$;

-- File a claim on a FOUND item. The row lock (FOR UPDATE) serialises concurrent claims:
-- the second claimant waits, then sees the new status and is rejected cleanly.
CREATE OR REPLACE PROCEDURE sp_file_claim(
    IN  p_item_id  integer,
    IN  p_claimant integer,
    IN  p_proof    text,
    OUT p_claim_id integer)
LANGUAGE plpgsql AS
$$
DECLARE
    it items%ROWTYPE;
    v_name text;
BEGIN
    SELECT * INTO it FROM items WHERE item_id = p_item_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'This item does not exist.';
    END IF;
    IF it.item_type <> 'found' THEN
        RAISE EXCEPTION 'Only found items can be claimed.';
    END IF;
    IF it.reporter_id = p_claimant THEN
        RAISE EXCEPTION 'You cannot claim an item that you reported yourself.';
    END IF;
    IF it.status = 'claim_pending' THEN
        RAISE EXCEPTION 'Another claim for this item is already waiting for review.';
    ELSIF it.status <> 'open' THEN
        RAISE EXCEPTION 'This item is no longer available (status: %).', it.status;
    END IF;
    IF char_length(btrim(coalesce(p_proof, ''))) < 10 THEN
        RAISE EXCEPTION 'Please describe proof of ownership in at least 10 characters.';
    END IF;

    INSERT INTO claims (item_id, claimant_id, proof_text)
    VALUES (p_item_id, p_claimant, btrim(p_proof))
    RETURNING claim_id INTO p_claim_id;

    UPDATE items SET status = 'claim_pending' WHERE item_id = p_item_id;

    SELECT full_name INTO v_name FROM users WHERE user_id = p_claimant;
    INSERT INTO notifications (user_id, kind, title, message, link)
    SELECT user_id, 'claim', 'New claim to review',
           format('%s submitted a claim for "%s".', v_name, it.title), '/admin/claims'
    FROM users WHERE role = 'admin' AND is_active;
END;
$$;

-- Admin approves a claim: claim approved, item returned, claimant's own matching lost
-- report resolved, and both people notified. All in one transaction.
CREATE OR REPLACE PROCEDURE sp_approve_claim(IN p_claim_id integer, IN p_admin integer)
LANGUAGE plpgsql AS
$$
DECLARE
    c  claims%ROWTYPE;
    it items%ROWTYPE;
BEGIN
    SELECT * INTO c FROM claims WHERE claim_id = p_claim_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'This claim does not exist.';
    END IF;
    IF c.status <> 'pending' THEN
        RAISE EXCEPTION 'This claim has already been %.', c.status;
    END IF;
    SELECT * INTO it FROM items WHERE item_id = c.item_id FOR UPDATE;

    UPDATE claims SET status = 'approved', reviewed_by = p_admin, reviewed_at = now()
    WHERE claim_id = c.claim_id;

    UPDATE items SET status = 'returned' WHERE item_id = it.item_id;

    UPDATE items l SET status = 'returned'
    FROM matches m
    WHERE m.found_item_id = it.item_id AND m.lost_item_id = l.item_id
      AND l.reporter_id = c.claimant_id AND l.status = 'open';

    PERFORM fn_notify(c.claimant_id, 'claim', 'Claim approved',
                      format('Your claim for "%s" was approved. Please collect it from the security office.', it.title),
                      '/items/' || it.item_id);
    PERFORM fn_notify(it.reporter_id, 'claim', 'Item returned to its owner',
                      format('Thank you! "%s" has been handed back to its owner.', it.title),
                      '/items/' || it.item_id);
END;
$$;

CREATE OR REPLACE PROCEDURE sp_reject_claim(IN p_claim_id integer, IN p_admin integer, IN p_note text)
LANGUAGE plpgsql AS
$$
DECLARE
    c  claims%ROWTYPE;
    it items%ROWTYPE;
BEGIN
    IF char_length(btrim(coalesce(p_note, ''))) < 5 THEN
        RAISE EXCEPTION 'Please give a short reason (at least 5 characters).';
    END IF;
    SELECT * INTO c FROM claims WHERE claim_id = p_claim_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'This claim does not exist.';
    END IF;
    IF c.status <> 'pending' THEN
        RAISE EXCEPTION 'This claim has already been %.', c.status;
    END IF;
    SELECT * INTO it FROM items WHERE item_id = c.item_id FOR UPDATE;

    UPDATE claims SET status = 'rejected', reviewed_by = p_admin, reviewed_at = now(), review_note = btrim(p_note)
    WHERE claim_id = c.claim_id;
    UPDATE items SET status = 'open' WHERE item_id = it.item_id AND status = 'claim_pending';

    PERFORM fn_notify(c.claimant_id, 'claim', 'Claim not approved',
                      format('Your claim for "%s" was not approved. Reason: %s', it.title, btrim(p_note)),
                      '/items/' || it.item_id);
END;
$$;

-- The reporter withdraws their own open report.
CREATE OR REPLACE PROCEDURE sp_close_item(IN p_item_id integer, IN p_user integer)
LANGUAGE plpgsql AS
$$
DECLARE it items%ROWTYPE;
BEGIN
    SELECT * INTO it FROM items WHERE item_id = p_item_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'This item does not exist.';
    END IF;
    IF it.reporter_id <> p_user THEN
        RAISE EXCEPTION 'Only the person who reported this item can close it.';
    END IF;
    IF it.status <> 'open' THEN
        RAISE EXCEPTION 'Only open reports can be closed (current status: %).', it.status;
    END IF;
    UPDATE items SET status = 'closed' WHERE item_id = p_item_id;
END;
$$;

-- Cursor example (Week 5): walk old open reports row by row and expire them.
-- UPDATE ... WHERE CURRENT OF changes exactly the row the cursor is positioned on.
CREATE OR REPLACE PROCEDURE sp_expire_old_items(IN p_days integer, OUT p_expired integer)
LANGUAGE plpgsql AS
$$
DECLARE
    cur CURSOR FOR
        SELECT item_id FROM items
        WHERE status = 'open' AND created_at < now() - make_interval(days => p_days)
        FOR UPDATE;
    v_id integer;
BEGIN
    p_expired := 0;
    OPEN cur;
    LOOP
        FETCH NEXT FROM cur INTO v_id;
        EXIT WHEN NOT FOUND;
        UPDATE items SET status = 'expired' WHERE CURRENT OF cur;
        p_expired := p_expired + 1;
    END LOOP;
    CLOSE cur;
END;
$$;

-- Cursor example: re-run matching for every open item (e.g. after changing the threshold).
CREATE OR REPLACE PROCEDURE sp_rematch_all(OUT p_new_matches integer)
LANGUAGE plpgsql AS
$$
DECLARE
    cur CURSOR FOR SELECT item_id FROM items WHERE status = 'open' ORDER BY item_id;
    v_id integer;
BEGIN
    p_new_matches := 0;
    OPEN cur;
    LOOP
        FETCH NEXT FROM cur INTO v_id;
        EXIT WHEN NOT FOUND;
        p_new_matches := p_new_matches + fn_match_item(v_id);
    END LOOP;
    CLOSE cur;
END;
$$;
