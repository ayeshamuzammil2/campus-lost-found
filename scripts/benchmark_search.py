"""Insert N random items (default 10000) so you can compare sequential scan and the HNSW index.

    python scripts/benchmark_search.py 10000      then run db/demos/04_explain_vector.sql

The rows belong to a throw-away user 'bench@campus.edu' and are removed with:  python scripts/benchmark_search.py clean
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.database import db  # noqa: E402
from app.services.embedding_service import to_pgvector  # noqa: E402


def main() -> None:
    db.bootstrap(); db.open()
    if len(sys.argv) > 1 and sys.argv[1] == "clean":
        db.execute("DELETE FROM items WHERE reporter_id IN (SELECT user_id FROM users WHERE email = 'bench@campus.edu')")
        print("Benchmark rows removed."); return
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
    row = db.fetch_one("INSERT INTO users (full_name, email, password_hash) VALUES ('Benchmark User', 'bench@campus.edu', 'x') "
                       "ON CONFLICT (lower(email)) DO UPDATE SET full_name = users.full_name RETURNING user_id")
    uid, rng = row["user_id"], np.random.default_rng(7)
    with db.connection() as conn:
        conn.execute("ALTER TABLE items DISABLE TRIGGER trg_items_match")   # no matching during bulk load
        for i in range(n):
            conn.execute("INSERT INTO items (item_type, reporter_id, category_id, location_id, title, description, desc_embedding, "
                         "image_embedding, event_date) VALUES ('found', %s, 1, 1, %s, 'Synthetic benchmark item', %s::vector, %s::vector, current_date)",
                         (uid, f"Bench {i}", to_pgvector(rng.normal(size=512) / 22), to_pgvector(rng.normal(size=512) / 22)))
        conn.execute("ALTER TABLE items ENABLE TRIGGER trg_items_match")
    db.execute("ANALYZE items")
    print(f"Inserted {n} synthetic items.")


if __name__ == "__main__":
    main()
