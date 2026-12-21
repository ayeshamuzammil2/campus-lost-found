"""Reporting, listing and viewing lost / found items."""
import json
from pathlib import Path

from PIL import Image

from ..config import settings
from ..database import db
from .embedding_service import EmbeddingService, to_pgvector
from .validators import ValidationFailed, parse_event_date, save_image

PAGE_SIZE = 12
STATUS_LABELS = {"open": "Open", "claim_pending": "Claim pending", "returned": "Returned",
                 "expired": "Expired", "closed": "Closed"}


class ItemService:
    def __init__(self, embedder: EmbeddingService):
        self.embedder = embedder

    # ---- reference data --------------------------------------------------------------------
    def categories(self) -> list[dict]:
        return db.fetch_all("SELECT category_id, name FROM categories ORDER BY (name = 'Other'), name")

    def locations(self) -> list[dict]:
        return db.fetch_all("SELECT location_id, name FROM locations ORDER BY (name = 'Other'), name")

    # ---- reporting -------------------------------------------------------------------------
    def report_item(self, user_id: int, item_type: str, form: dict, image: Image.Image | None) -> tuple[int, int]:
        """Validate, embed (text + optional photo) and store an item through sp_report_item.
        The AFTER INSERT trigger inside PostgreSQL then performs the vector matching."""
        errors: dict[str, str] = {}
        title = " ".join((form.get("title") or "").split())
        description = " ".join((form.get("description") or "").split())
        color = " ".join((form.get("color") or "").split())
        brand = " ".join((form.get("brand") or "").split())

        if not 3 <= len(title) <= 120:
            errors["title"] = "Title must be between 3 and 120 characters."
        if len(description) < 10:
            errors["description"] = "Describe the item in at least 10 characters (colour, size, marks, contents)."
        elif len(description) > 600:
            errors["description"] = "Description must be 600 characters or fewer."
        if len(color) > 30:
            errors["color"] = "Colour must be 30 characters or fewer."
        if len(brand) > 40:
            errors["brand"] = "Brand must be 40 characters or fewer."

        category_id = self._valid_id("categories", "category_id", form.get("category_id"))
        location_id = self._valid_id("locations", "location_id", form.get("location_id"))
        if category_id is None:
            errors["category_id"] = "Select a category."
        if location_id is None:
            errors["location_id"] = "Select a location."
        event_date, date_error = parse_event_date(form.get("event_date") or "")
        if date_error:
            errors["event_date"] = date_error
        if errors:
            raise ValidationFailed(errors)

        attributes = {k: v for k, v in (("color", color), ("brand", brand)) if v}
        text_vec = self.embedder.embed_text(self.embedder.build_item_text(title, description, attributes))
        image_vec = self.embedder.embed_image(image) if image is not None else None
        image_name = save_image(image) if image is not None else None

        try:
            with db.connection() as conn:
                row = conn.execute(
                    "CALL sp_report_item(%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::vector, %s::vector, %s, NULL, NULL)",
                    (item_type, user_id, category_id, location_id, title, description, json.dumps(attributes),
                     image_name, to_pgvector(text_vec), to_pgvector(image_vec) if image_vec is not None else None,
                     event_date)).fetchone()
        except Exception:
            if image_name:
                Path(settings.upload_dir, image_name).unlink(missing_ok=True)
            raise
        return row["p_item_id"], row["p_match_count"]

    @staticmethod
    def _valid_id(table: str, column: str, raw) -> int | None:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return None
        if table not in ("categories", "locations"):
            return None
        row = db.fetch_one(f"SELECT 1 AS ok FROM {table} WHERE {column} = %s", (value,))
        return value if row else None

    # ---- listing ---------------------------------------------------------------------------
    def list_items(self, *, item_type: str = "any", status: str = "open", category_id: int | None = None,
                   location_id: int | None = None, reporter_id: int | None = None,
                   date_from=None, date_to=None, page: int = 1, per_page: int = PAGE_SIZE) -> tuple[list[dict], int]:
        where, params = ["TRUE"], []
        if item_type in ("lost", "found"):
            where.append("item_type = %s"); params.append(item_type)
        if status != "all":
            where.append("status = %s"); params.append(status)
        if category_id:
            where.append("category_id = %s"); params.append(category_id)
        if location_id:
            where.append("location_id = %s"); params.append(location_id)
        if reporter_id:
            where.append("reporter_id = %s"); params.append(reporter_id)
        if date_from:
            where.append("event_date >= %s"); params.append(date_from)
        if date_to:
            where.append("event_date <= %s"); params.append(date_to)
        clause = " AND ".join(where)
        total = int(db.fetch_one(f"SELECT count(*) AS n FROM v_items_detail WHERE {clause}", params)["n"])
        rows = db.fetch_all(f"SELECT * FROM v_items_detail WHERE {clause} ORDER BY created_at DESC, item_id DESC "
                            f"LIMIT %s OFFSET %s", params + [per_page, (max(page, 1) - 1) * per_page])
        return rows, total

    def get_item(self, item_id: int) -> dict | None:
        return db.fetch_one("SELECT * FROM v_items_detail WHERE item_id = %s", (item_id,))

    def related_matches(self, item: dict) -> list[dict]:
        """Open items on the other side that the matching engine linked to this item."""
        if item["item_type"] == "lost":
            sql = ("SELECT d.*, m.score, m.match_basis FROM matches m JOIN v_items_detail d ON d.item_id = m.found_item_id "
                   "WHERE m.lost_item_id = %s AND d.status IN ('open', 'claim_pending') ORDER BY m.score DESC")
        else:
            sql = ("SELECT d.*, m.score, m.match_basis FROM matches m JOIN v_items_detail d ON d.item_id = m.lost_item_id "
                   "WHERE m.found_item_id = %s AND d.status IN ('open', 'claim_pending') ORDER BY m.score DESC")
        return db.fetch_all(sql, (item["item_id"],))

    def user_matches(self, user_id: int) -> list[dict]:
        return db.fetch_all(
            """SELECT m.match_id, m.score, m.match_basis, m.created_at,
                      l.item_id AS lost_id, l.title AS lost_title, l.image_path AS lost_image, l.reporter_id AS lost_reporter,
                      f.item_id AS found_id, f.title AS found_title, f.image_path AS found_image,
                      f.status AS found_status, f.reporter_id AS found_reporter
               FROM matches m
               JOIN items l ON l.item_id = m.lost_item_id
               JOIN items f ON f.item_id = m.found_item_id
               WHERE (l.reporter_id = %s OR f.reporter_id = %s)
                 AND l.status = 'open' AND f.status IN ('open', 'claim_pending')
               ORDER BY m.score DESC, m.created_at DESC""", (user_id, user_id))

    def close_item(self, item_id: int, user_id: int) -> None:
        with db.connection() as conn:
            conn.execute("CALL sp_close_item(%s, %s)", (item_id, user_id))

    def user_stats(self, user_id: int) -> dict:
        return db.fetch_one("SELECT * FROM fn_user_stats(%s)", (user_id,))
