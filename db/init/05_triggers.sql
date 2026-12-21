-- =====================================================================
-- CampusFinder: 05_triggers.sql
-- BEFORE triggers validate / adjust the incoming row; AFTER triggers react to a
-- change that has already succeeded (matching, notifications, auditing).
-- =====================================================================

-- BEFORE UPDATE: keep updated_at current.
CREATE OR REPLACE FUNCTION fn_trg_set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS
$$ BEGIN NEW.updated_at := now(); RETURN NEW; END; $$;

DROP TRIGGER IF EXISTS trg_items_updated_at ON items;
CREATE TRIGGER trg_items_updated_at BEFORE UPDATE ON items
FOR EACH ROW EXECUTE FUNCTION fn_trg_set_updated_at();

-- AFTER INSERT on items: run the vector matching engine for the new item.
CREATE OR REPLACE FUNCTION fn_trg_match_item() RETURNS trigger
LANGUAGE plpgsql AS
$$ BEGIN PERFORM fn_match_item(NEW.item_id); RETURN NEW; END; $$;

DROP TRIGGER IF EXISTS trg_items_match ON items;
CREATE TRIGGER trg_items_match AFTER INSERT ON items
FOR EACH ROW EXECUTE FUNCTION fn_trg_match_item();

-- AFTER INSERT on matches: tell both people. (Two levels of chaining at most.)
CREATE OR REPLACE FUNCTION fn_trg_notify_match() RETURNS trigger
LANGUAGE plpgsql AS
$$
DECLARE
    l items%ROWTYPE;
    f items%ROWTYPE;
    pct integer := round(NEW.score * 100);
BEGIN
    SELECT * INTO l FROM items WHERE item_id = NEW.lost_item_id;
    SELECT * INTO f FROM items WHERE item_id = NEW.found_item_id;
    PERFORM fn_notify(l.reporter_id, 'match', 'Possible match for your lost item',
                      format('A found item "%s" looks like your lost "%s" (%s%% match). Open it to review and claim.',
                             f.title, l.title, pct),
                      '/items/' || f.item_id);
    PERFORM fn_notify(f.reporter_id, 'match', 'Your found item may have an owner',
                      format('A lost report "%s" looks similar to the item you found, "%s" (%s%% match).',
                             l.title, f.title, pct),
                      '/items/' || l.item_id);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_matches_notify ON matches;
CREATE TRIGGER trg_matches_notify AFTER INSERT ON matches
FOR EACH ROW EXECUTE FUNCTION fn_trg_notify_match();

-- BEFORE INSERT on claims: business-rule validation that must hold no matter who inserts.
CREATE OR REPLACE FUNCTION fn_trg_validate_claim() RETURNS trigger
LANGUAGE plpgsql AS
$$
DECLARE it items%ROWTYPE;
BEGIN
    SELECT * INTO it FROM items WHERE item_id = NEW.item_id;
    IF it.item_type <> 'found' THEN
        RAISE EXCEPTION 'Only found items can be claimed.';
    END IF;
    IF it.reporter_id = NEW.claimant_id THEN
        RAISE EXCEPTION 'You cannot claim an item that you reported yourself.';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_claims_validate ON claims;
CREATE TRIGGER trg_claims_validate BEFORE INSERT ON claims
FOR EACH ROW EXECUTE FUNCTION fn_trg_validate_claim();

-- AFTER INSERT/UPDATE on items: audit trail (embeddings are NOT copied, they are large).
CREATE OR REPLACE FUNCTION fn_trg_audit_items() RETURNS trigger
LANGUAGE plpgsql AS
$$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO audit_log (table_name, record_id, action, new_data)
        VALUES ('items', NEW.item_id, 'INSERT',
                jsonb_build_object('title', NEW.title, 'type', NEW.item_type, 'status', NEW.status));
    ELSIF OLD.status IS DISTINCT FROM NEW.status THEN
        INSERT INTO audit_log (table_name, record_id, action, old_data, new_data)
        VALUES ('items', NEW.item_id, 'STATUS CHANGE',
                jsonb_build_object('title', OLD.title, 'status', OLD.status),
                jsonb_build_object('title', NEW.title, 'status', NEW.status));
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_items_audit ON items;
CREATE TRIGGER trg_items_audit AFTER INSERT OR UPDATE ON items
FOR EACH ROW EXECUTE FUNCTION fn_trg_audit_items();

-- AFTER INSERT/UPDATE on claims: audit trail.
CREATE OR REPLACE FUNCTION fn_trg_audit_claims() RETURNS trigger
LANGUAGE plpgsql AS
$$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO audit_log (table_name, record_id, action, new_data)
        VALUES ('claims', NEW.claim_id, 'INSERT',
                jsonb_build_object('item_id', NEW.item_id, 'claimant_id', NEW.claimant_id, 'status', NEW.status));
    ELSIF OLD.status IS DISTINCT FROM NEW.status THEN
        INSERT INTO audit_log (table_name, record_id, action, old_data, new_data)
        VALUES ('claims', NEW.claim_id, 'STATUS CHANGE',
                jsonb_build_object('status', OLD.status),
                jsonb_build_object('status', NEW.status, 'reviewed_by', NEW.reviewed_by));
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_claims_audit ON claims;
CREATE TRIGGER trg_claims_audit AFTER INSERT OR UPDATE ON claims
FOR EACH ROW EXECUTE FUNCTION fn_trg_audit_claims();
