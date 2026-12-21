"""In-app notifications (rows are created by database triggers and procedures)."""
from ..database import db


class NotificationService:
    def unread_count(self, user_id: int) -> int:
        row = db.fetch_one("SELECT count(*) AS n FROM notifications WHERE user_id = %s AND NOT is_read", (user_id,))
        return int(row["n"])

    def recent(self, user_id: int, limit: int = 6) -> list[dict]:
        return db.fetch_all("SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC, notification_id DESC "
                            "LIMIT %s", (user_id, limit))

    def page(self, user_id: int, page: int, per_page: int = 15) -> tuple[list[dict], int]:
        total = int(db.fetch_one("SELECT count(*) AS n FROM notifications WHERE user_id = %s", (user_id,))["n"])
        rows = db.fetch_all("SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC, notification_id DESC "
                            "LIMIT %s OFFSET %s", (user_id, per_page, (page - 1) * per_page))
        return rows, total

    def mark_read(self, user_id: int, notification_id: int) -> None:
        db.execute("UPDATE notifications SET is_read = TRUE WHERE notification_id = %s AND user_id = %s",
                   (notification_id, user_id))

    def mark_all_read(self, user_id: int) -> int:
        return db.execute("UPDATE notifications SET is_read = TRUE WHERE user_id = %s AND NOT is_read", (user_id,))
