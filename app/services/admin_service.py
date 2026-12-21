"""Admin features: dashboard statistics, database insights, settings, users, audit log, warehouse."""
import re
import time

from ..database import db

_last_refresh = {"t": 0.0, "label": "never"}
_VECTOR_LITERAL = re.compile(r"'\[[^\]]{40,}\]'")


class AdminService:
    # ---- dashboard -------------------------------------------------------------------------
    def ensure_fresh(self, max_age: int = 60) -> None:
        """Refresh the materialized views if they are older than max_age seconds."""
        if time.time() - _last_refresh["t"] > max_age:
            self.refresh_views()

    def refresh_views(self) -> str:
        with db.connection() as conn:
            conn.execute("REFRESH MATERIALIZED VIEW mv_daily_stats")
            conn.execute("REFRESH MATERIALIZED VIEW mv_category_stats")
        _last_refresh["t"] = time.time()
        _last_refresh["label"] = time.strftime("%H:%M:%S")
        return _last_refresh["label"]

    @staticmethod
    def last_refresh_label() -> str:
        return _last_refresh["label"]

    def dashboard(self) -> dict:
        totals = db.fetch_one(
            """SELECT count(*) FILTER (WHERE item_type = 'lost')  AS lost,
                      count(*) FILTER (WHERE item_type = 'found') AS found,
                      count(*) FILTER (WHERE status = 'open')     AS open_items,
                      count(*) FILTER (WHERE status = 'returned') AS returned
               FROM items""")
        totals["pending_claims"] = int(db.fetch_one("SELECT count(*) AS n FROM claims WHERE status = 'pending'")["n"])
        totals["students"] = int(db.fetch_one("SELECT count(*) AS n FROM users WHERE role = 'student'")["n"])
        totals["matches"] = int(db.fetch_one("SELECT count(*) AS n FROM matches")["n"])
        daily = db.fetch_all("SELECT day, lost_reported, found_reported, returned FROM mv_daily_stats ORDER BY day")
        cats = db.fetch_all("SELECT category_name, lost_count, found_count FROM mv_category_stats "
                            "WHERE lost_count + found_count > 0 ORDER BY lost_count + found_count DESC LIMIT 8")
        statuses = db.fetch_all("SELECT status, count(*) AS n FROM items GROUP BY status ORDER BY status")
        recent_claims = db.fetch_all("SELECT * FROM v_claim_overview ORDER BY created_at DESC LIMIT 5")
        return {"totals": totals, "daily": daily, "categories": cats, "statuses": statuses,
                "recent_claims": recent_claims}

    # ---- items / users / audit -------------------------------------------------------------
    def list_users(self) -> list[dict]:
        return db.fetch_all(
            """SELECT u.user_id, u.full_name, u.email, u.phone, u.role, u.is_active, u.created_at, u.last_login,
                      (SELECT count(*) FROM items i WHERE i.reporter_id = u.user_id) AS reports
               FROM users u ORDER BY u.role, u.created_at DESC""")

    def set_user_active(self, user_id: int, active: bool, acting_admin: int) -> None:
        if user_id == acting_admin:
            raise ValueError("You cannot change your own account status.")
        n = db.execute("UPDATE users SET is_active = %s, failed_attempts = 0, locked_until = NULL "
                       "WHERE user_id = %s AND role = 'student'", (active, user_id))
        if n == 0:
            raise ValueError("Only student accounts can be activated or deactivated.")

    def audit_page(self, page: int, per_page: int = 20) -> tuple[list[dict], int]:
        total = int(db.fetch_one("SELECT count(*) AS n FROM audit_log")["n"])
        rows = db.fetch_all("SELECT * FROM audit_log ORDER BY audit_id DESC LIMIT %s OFFSET %s",
                            (per_page, (max(page, 1) - 1) * per_page))
        return rows, total

    # ---- database insights -----------------------------------------------------------------
    def get_settings(self) -> dict:
        return db.fetch_one("SELECT * FROM settings WHERE id = 1")

    def update_settings(self, values: dict) -> None:
        db.execute(
            """UPDATE settings SET match_threshold = %(match_threshold)s, min_search_score = %(min_search_score)s,
                      img_floor = %(img_floor)s, txt_floor = %(txt_floor)s, cross_low = %(cross_low)s,
                      cross_high = %(cross_high)s, expire_days = %(expire_days)s WHERE id = 1""", values)

    def db_facts(self) -> dict:
        ext = db.fetch_one("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        version = db.fetch_one("SHOW server_version")
        counts = db.fetch_one("SELECT count(*) AS items, count(image_embedding) AS with_images FROM items")
        indexes = db.fetch_all(
            """SELECT indexname, pg_size_pretty(pg_relation_size(indexname::regclass)) AS size, indexdef
               FROM pg_indexes WHERE tablename = 'items' ORDER BY indexname""")
        for ix in indexes:
            ix["is_vector"] = "hnsw" in ix["indexdef"]
        return {"pgvector": ext["extversion"] if ext else "not installed", "postgres": version["server_version"],
                "counts": counts, "indexes": indexes}

    def explain_vector_search(self, mode: str) -> dict:
        """Run EXPLAIN ANALYZE on a real nearest-neighbour query, using the vector of a random stored photo."""
        sample = db.fetch_one("SELECT item_id, image_embedding::text AS v FROM items "
                              "WHERE image_embedding IS NOT NULL AND status = 'open' ORDER BY random() LIMIT 1")
        if not sample:
            return {"error": "Add at least one open item with a photo to run the vector query."}
        sql = ("EXPLAIN (ANALYZE, TIMING ON, SUMMARY ON) SELECT item_id FROM items WHERE status = 'open' "
               "ORDER BY image_embedding <=> %s::vector LIMIT 10")
        settings_sql = {"index": ["SET LOCAL enable_seqscan = off"],
                        "seq": ["SET LOCAL enable_indexscan = off", "SET LOCAL enable_bitmapscan = off"]}.get(mode, [])
        with db.connection() as conn:
            for s in settings_sql:
                conn.execute(s)
            lines = [r["QUERY PLAN"] for r in conn.execute(sql, (sample["v"],)).fetchall()]
        text = _VECTOR_LITERAL.sub("'[ ...512 values... ]'", "\n".join(lines))
        exec_ms = next((float(m.group(1)) for l in lines if (m := re.search(r"Execution Time: ([\d.]+) ms", l))), None)
        return {"plan": text, "mode": mode, "exec_ms": exec_ms,
                "uses_hnsw": "hnsw" in text, "query": sql.replace("EXPLAIN (ANALYZE, TIMING ON, SUMMARY ON) ", "")}

    def run_expire(self, days: int) -> int:
        with db.connection() as conn:
            return conn.execute("CALL sp_expire_old_items(%s, NULL)", (days,)).fetchone()["p_expired"]

    def run_rematch(self) -> int:
        with db.connection() as conn:
            return conn.execute("CALL sp_rematch_all(NULL)").fetchone()["p_new_matches"]

    def run_etl(self) -> int:
        with db.connection() as conn:
            return conn.execute("CALL sp_run_etl(NULL)").fetchone()["p_rows"]

    def dynamic_report(self, view: str, limit: int) -> list[dict]:
        with db.connection() as conn:
            rows = conn.execute("SELECT * FROM fn_dynamic_report(%s, %s)", (view, limit)).fetchall()
        return [r["fn_dynamic_report"] for r in rows]

    # ---- warehouse analytics (star schema) -------------------------------------------------
    def analytics(self) -> dict:
        loaded = int(db.fetch_one("SELECT count(*) AS n FROM fact_item_event")["n"])
        if not loaded:
            return {"loaded": 0}
        by_month = db.fetch_all(
            """SELECT d.year_num, d.month_num, d.month_name,
                      sum(f.items_reported) AS reported, sum(f.was_matched) AS matched, sum(f.was_returned) AS returned
               FROM fact_item_event f JOIN dim_date d ON d.date_id = f.date_id
               GROUP BY d.year_num, d.month_num, d.month_name ORDER BY d.year_num, d.month_num""")
        by_location = db.fetch_all(
            """SELECT l.location_name, sum(f.items_reported) AS reported, sum(f.was_returned) AS returned
               FROM fact_item_event f JOIN dim_location l ON l.location_key = f.location_key
               GROUP BY l.location_name ORDER BY reported DESC LIMIT 8""")
        by_category = db.fetch_all(
            """SELECT c.category_name, sum(f.items_reported) AS reported, sum(f.was_matched) AS matched,
                      round(100.0 * sum(f.was_returned) / NULLIF(sum(f.items_reported), 0), 1) AS return_rate
               FROM fact_item_event f JOIN dim_category c ON c.category_key = f.category_key
               GROUP BY c.category_name ORDER BY reported DESC""")
        return {"loaded": loaded, "by_month": by_month, "by_location": by_location, "by_category": by_category}
