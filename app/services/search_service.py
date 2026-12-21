"""Hybrid search: SQL filters + CLIP vector similarity through fn_hybrid_search()."""
from PIL import Image

from ..database import db
from .embedding_service import EmbeddingService, to_pgvector


class SearchService:
    def __init__(self, embedder: EmbeddingService):
        self.embedder = embedder

    def search(self, *, text: str = "", image: Image.Image | None = None, item_type: str = "found",
               category_id: int | None = None, location_id: int | None = None,
               date_from=None, date_to=None, limit: int = 12) -> list[dict]:
        text = " ".join((text or "").split())
        text_vec = to_pgvector(self.embedder.embed_text(text)) if text else None
        image_vec = to_pgvector(self.embedder.embed_image(image)) if image is not None else None
        if text_vec is None and image_vec is None:
            return []

        with db.connection() as conn:
            hits = conn.execute(
                "SELECT * FROM fn_hybrid_search(%s::vector, %s::vector, %s, %s, %s, %s, %s, %s)",
                (text_vec, image_vec, item_type, category_id, location_id, date_from, date_to, limit)).fetchall()
            if not hits:
                return []
            ids = [h["item_id"] for h in hits]
            details = {r["item_id"]: r for r in conn.execute(
                "SELECT * FROM v_items_detail WHERE item_id = ANY(%s)", (ids,)).fetchall()}
        results = []
        for h in hits:
            row = dict(details[h["item_id"]])
            row["score"], row["basis"] = h["score"], h["basis"]
            results.append(row)
        return results
