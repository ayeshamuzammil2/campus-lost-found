"""Claim workflow. The real work (locking, validation, status changes) lives in stored procedures."""
from ..database import db


class ClaimService:
    def file_claim(self, item_id: int, user_id: int, proof: str) -> int:
        with db.connection() as conn:
            row = conn.execute("CALL sp_file_claim(%s, %s, %s, NULL)", (item_id, user_id, proof)).fetchone()
        return row["p_claim_id"]

    def approve(self, claim_id: int, admin_id: int) -> None:
        with db.connection() as conn:
            conn.execute("CALL sp_approve_claim(%s, %s)", (claim_id, admin_id))

    def reject(self, claim_id: int, admin_id: int, note: str) -> None:
        with db.connection() as conn:
            conn.execute("CALL sp_reject_claim(%s, %s, %s)", (claim_id, admin_id, note))

    def for_user(self, user_id: int) -> list[dict]:
        return db.fetch_all("SELECT * FROM v_claim_overview WHERE claimant_id = %s ORDER BY created_at DESC", (user_id,))

    def user_claim_on_item(self, user_id: int, item_id: int) -> dict | None:
        return db.fetch_one("SELECT claim_id, status, review_note FROM claims WHERE claimant_id = %s AND item_id = %s "
                            "ORDER BY created_at DESC LIMIT 1", (user_id, item_id))

    def list_admin(self, status: str = "pending", page: int = 1, per_page: int = 15) -> tuple[list[dict], int]:
        where, params = "", []
        if status in ("pending", "approved", "rejected"):
            where, params = "WHERE status = %s", [status]
        total = int(db.fetch_one(f"SELECT count(*) AS n FROM v_claim_overview {where}", params)["n"])
        rows = db.fetch_all(f"SELECT * FROM v_claim_overview {where} ORDER BY created_at DESC LIMIT %s OFFSET %s",
                            params + [per_page, (max(page, 1) - 1) * per_page])
        return rows, total
