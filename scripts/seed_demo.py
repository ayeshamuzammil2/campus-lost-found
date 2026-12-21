"""Optional: fill the database with demo students, reports, matches and claims, using real photos.

    python scripts/fetch_demo_images.py     (once: downloads the real photos)
    python scripts/seed_demo.py             (creates the demo data)
    python scripts/seed_demo.py --reset     (removes the old demo data first, then creates it again)

Demo students (password Student@123): ayesha@campus.edu, bilal@campus.edu, hamza@campus.edu
Photos are read from scripts/demo_images/<name>.jpg. A report whose photo is missing is created without a photo.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import db  # noqa: E402
from app.deps import init_services, services  # noqa: E402
from app.services.validators import ValidationFailed  # noqa: E402

PASSWORD = "Student@123"
IMAGES = Path(__file__).resolve().parent / "demo_images"
STUDENTS = [("Ayesha Khan", "ayesha@campus.edu", "03001234567"), ("Bilal Ahmed", "bilal@campus.edu", "03211234567"),
            ("Hamza Tariq", "hamza@campus.edu", "03331234567")]

# (type, reporter index, title, description, category, location, colour, brand, photo name, days ago)
ITEMS = [
    ("lost", 0, "Black leather wallet", "Black leather bi-fold wallet with a blue stitched edge. Contains a student card and some cash.", "Wallets & Purses", "Main Library", "Black", "", "black-leather-wallet", 6),
    ("found", 2, "Dark brown purse", "Dark leather wallet with blue stitching found on a study table near the second floor.", "Wallets & Purses", "Main Library", "Brown", "", "dark-brown-purse", 5),
    ("lost", 1, "Silver iPhone 13", "Silver iPhone 13 with a clear case and a cracked corner. Lock screen shows a mountain photo.", "Electronics", "Cafeteria", "Silver", "Apple", "silver-iphone-13", 9),
    ("found", 0, "Apple smartphone", "Silver Apple phone in a transparent case found on a cafeteria bench.", "Electronics", "Cafeteria", "Silver", "Apple", "apple-smartphone", 8),
    ("lost", 2, "Blue laptop backpack", "Navy blue backpack with a laptop sleeve and a small keychain on the zip.", "Bags & Backpacks", "Engineering Block", "Blue", "", "blue-laptop-backpack", 14),
    ("found", 1, "Navy rucksack", "Dark blue rucksack with padded back found in classroom E-204.", "Bags & Backpacks", "Engineering Block", "Navy", "", "navy-rucksack", 12),
    ("found", 1, "Green steel water bottle", "Green insulated steel bottle with a dent near the bottom.", "Bottles & Lunch Boxes", "Sports Ground", "Green", "", "green-steel-bottle", 3),
    ("lost", 0, "Car keys with red keychain", "Toyota car key with a red leather keychain.", "Keys", "Parking Area", "Red", "Toyota", "car-keys-red", 4),
    ("found", 2, "Scientific calculator", "Casio scientific calculator with name sticker partly peeled.", "Books & Stationery", "Computer Science Department", "Black", "Casio", "scientific-calculator", 2),
    ("lost", 1, "Grey hoodie", "Grey zip-up hoodie with the university logo on the chest.", "Clothing", "Auditorium", "Grey", "", "grey-hoodie", 11),
    ("found", 0, "Student ID card", "University student card in a blue holder found near the admin block.", "ID Cards & Documents", "Admin Block", "Blue", "", "student-id-card", 1),
]


def load_photo(name: str) -> Image.Image | None:
    path = IMAGES / f"{name}.jpg"
    if not path.exists():
        return None
    try:
        with Image.open(path) as img:
            return img.convert("RGB")
    except OSError:
        print("Could not read", path.name)
        return None


def reset() -> None:
    """Remove the demo students, their reports, claims, notifications and uploaded photos."""
    emails = [s[1] for s in STUDENTS]
    with db.connection() as conn:
        ids = [r["user_id"] for r in conn.execute("SELECT user_id FROM users WHERE lower(email) = ANY(%s)", (emails,)).fetchall()]
        if not ids:
            print("No old demo data found.")
            return
        files = [r["image_path"] for r in conn.execute(
            "SELECT image_path FROM items WHERE reporter_id = ANY(%s) AND image_path IS NOT NULL", (ids,)).fetchall()]
        conn.execute("DELETE FROM claims WHERE claimant_id = ANY(%s) OR item_id IN "
                     "(SELECT item_id FROM items WHERE reporter_id = ANY(%s))", (ids, ids))
        conn.execute("DELETE FROM items WHERE reporter_id = ANY(%s)", (ids,))
        conn.execute("DELETE FROM notifications WHERE user_id = ANY(%s) OR (kind IN ('claim', 'match') AND "
                     "user_id IN (SELECT user_id FROM users WHERE role = 'admin'))", (ids,))
        conn.execute("DELETE FROM users WHERE user_id = ANY(%s)", (ids,))
    for name in files:
        Path(settings.upload_dir, name).unlink(missing_ok=True)
    print(f"Old demo data removed ({len(ids)} students, {len(files)} photos).")


def main() -> None:
    db.bootstrap(); db.open()
    if "--reset" in sys.argv:
        reset()
    init_services(); services.auth.ensure_admin()
    if db.fetch_one("SELECT 1 AS ok FROM users WHERE email = %s", (STUDENTS[0][1],)):
        print("Demo data already exists. Run with --reset to rebuild it."); return
    missing = [i[8] for i in ITEMS if not (IMAGES / f"{i[8]}.jpg").exists()]
    if missing:
        print(f"Warning: {len(missing)} photo(s) missing in scripts/demo_images. Run: python scripts/fetch_demo_images.py")
    ids = []
    for name, email, phone in STUDENTS:
        ids.append(services.auth.register(name, email, phone, PASSWORD, PASSWORD))
    cats = {r["name"]: r["category_id"] for r in services.items.categories()}
    locs = {r["name"]: r["location_id"] for r in services.items.locations()}
    admin_id = db.fetch_one("SELECT user_id FROM users WHERE role = 'admin' LIMIT 1")["user_id"]
    created = []
    for kind, who, title, desc, cat, loc, colour, brand, photo, days in ITEMS:
        when = date.today() - timedelta(days=days)
        form = {"title": title, "description": desc, "category_id": cats[cat], "location_id": locs[loc],
                "event_date": when.isoformat(), "color": colour, "brand": brand}
        try:
            item_id, _ = services.items.report_item(ids[who], kind, form, load_photo(photo))
        except ValidationFailed as exc:
            print("Skipped", title, exc.errors); continue
        db.execute("UPDATE items SET created_at = %s WHERE item_id = %s",
                   (when.isoformat() + " 10:00+00", item_id))
        created.append((kind, title, item_id))
    found = {t: i for k, t, i in created if k == "found"}
    # one approved and one pending claim so every dashboard has content
    try:
        c1 = services.claims.file_claim(found["Apple smartphone"], ids[1], "Lock screen is a mountain photo and the case has a crack.")
        services.claims.approve(c1, admin_id)
        services.claims.file_claim(found["Dark brown purse"], ids[0], "It holds my student card and has blue stitching along the edge.")
    except Exception as exc:  # noqa: BLE001
        print("Claim seeding skipped:", exc)
    services.admin.refresh_views()
    print(f"Done. {len(created)} demo reports created. Sign in with ayesha@campus.edu / {PASSWORD}")


if __name__ == "__main__":
    main()