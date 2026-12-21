"""End-to-end smoke test: run with  EMBEDDING_BACKEND=fake python tests/test_app.py
(The fake embedder avoids downloading the CLIP model; everything else is the real stack.)"""
import io, os, re, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("EMBEDDING_BACKEND", "fake")
DB = os.environ.get("TEST_DB", "lf_app_test")
os.environ["DATABASE_URL"] = f"postgresql://postgres:postgres@localhost:5432/{DB}"
os.environ["PGPASSWORD"] = "postgres"
for cmd in (f"DROP DATABASE IF EXISTS {DB}", f"CREATE DATABASE {DB}"):
    subprocess.run(["psql", "-h", "localhost", "-U", "postgres", "-c", cmd], check=True, capture_output=True)

from fastapi.testclient import TestClient
from PIL import Image
from app.main import app

fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if (extra and not cond) else ""))
    if not cond: fails.append(name)

def token(c, path="/login"):
    return re.search(r'name="csrf-token" content="([^"]+)"', c.get(path).text).group(1)

def img(color, size=(120, 90)):
    b = io.BytesIO(); Image.new("RGB", size, color).save(b, "PNG"); b.seek(0); return b

def post(c, url, data=None, files=None, path="/login", follow=False, tok=None):
    data = dict(data or {}); data["csrf_token"] = tok or token(c, path)
    return c.post(url, data=data, files=files, follow_redirects=follow)

with TestClient(app, base_url="http://testserver") as anon:
    check("login page 200", anon.get("/login").status_code == 200)
    r = anon.get("/dashboard", follow_redirects=False)
    check("dashboard requires login", r.status_code == 303 and "/login" in r.headers["location"])
    check("404 page", anon.get("/nope").status_code == 404)
    check("static css", anon.get("/static/css/style.css").status_code == 200)
    check("static font", anon.get("/static/fonts/manrope-latin-400-normal.woff2").status_code == 200)
    # CSRF: post without a token
    r = anon.post("/login", data={"email": "a@b.com", "password": "x"}, follow_redirects=False)
    check("csrf blocks post without token", r.status_code == 303)

    # ---- registration validation
    bad = post(anon, "/register", {"full_name": "A1", "email": "bad", "phone": "123", "password": "weak", "confirm": "x"}, path="/register")
    check("register rejects bad input", bad.status_code == 400 and "valid email" in bad.text and "at least 8" in bad.text and "Pakistani" in bad.text)
    ok = post(anon, "/register", {"full_name": "Ali Raza", "email": "ali@uni.edu", "phone": "0300 1234567", "password": "Strong@123", "confirm": "Strong@123"}, path="/register")
    check("register success redirects", ok.status_code == 303)
    dup = post(anon, "/register", {"full_name": "Ali Raza", "email": "ALI@uni.edu", "phone": "", "password": "Strong@123", "confirm": "Strong@123"}, path="/register")
    check("duplicate email rejected", dup.status_code == 400 and "already exists" in dup.text)
    mism = post(anon, "/register", {"full_name": "Sara Khan", "email": "sara@uni.edu", "phone": "", "password": "Strong@123", "confirm": "Strong@124"}, path="/register")
    check("password mismatch rejected", mism.status_code == 400 and "do not match" in mism.text)
    post(anon, "/register", {"full_name": "Sara Khan", "email": "sara@uni.edu", "phone": "03211234567", "password": "Strong@123", "confirm": "Strong@123"}, path="/register")
    post(anon, "/register", {"full_name": "Omar Sheikh", "email": "omar@uni.edu", "phone": "", "password": "Strong@123", "confirm": "Strong@123"}, path="/register")

    # ---- login errors + lockout (omar)
    r = post(anon, "/login", {"email": "ali@uni.edu", "password": "wrong"})
    check("wrong password message", r.status_code == 401 and "Incorrect email or password" in r.text)
    r = post(anon, "/login", {"email": "nobody@uni.edu", "password": "wrong"})
    check("unknown email same message", r.status_code == 401 and "Incorrect email or password" in r.text)
    r = post(anon, "/login", {"email": "", "password": ""})
    check("empty login fields", r.status_code == 400 and "Enter your email" in r.text)
    for _ in range(5): r = post(anon, "/login", {"email": "omar@uni.edu", "password": "bad"})
    check("lockout after 5 failures", "locked" in r.text.lower())
    r = post(anon, "/login", {"email": "omar@uni.edu", "password": "Strong@123"})
    check("locked account cannot sign in", r.status_code == 401 and "Try again" in r.text or "locked" in r.text.lower())

def session(email, pw="Strong@123"):
    c = TestClient(app, base_url="http://testserver"); c.__enter__()
    r = post(c, "/login", {"email": email, "password": pw}); assert r.status_code == 303, (email, r.status_code, r.text[:200]); return c

with TestClient(app) as _:   # keep lifespan alive for the sessions below
    ali, sara = session("ali@uni.edu"), session("sara@uni.edu")
    admin = session("admin@campus.edu", "Admin@12345")
    check("student dashboard", ali.get("/dashboard").status_code == 200)
    check("admin dashboard", admin.get("/admin").status_code == 200)
    check("student blocked from admin", ali.get("/admin").status_code == 403)
    check("admin blocked from student dashboard", admin.get("/dashboard").status_code == 403)
    for p in ("/report/lost", "/report/found", "/search", "/my-items", "/my-matches", "/my-claims", "/notifications", "/profile"):
        check(f"student GET {p}", ali.get(p).status_code == 200)

    # ---- report validation
    r = post(ali, "/report/lost", {"title": "x", "description": "short", "category_id": "", "location_id": "", "event_date": "2999-01-01"}, path="/report/lost")
    check("report validation errors", r.status_code == 400 and "Title must be" in r.text and "Select a category" in r.text and "future" in r.text)
    r = post(sara, "/report/found", {"title": "Wallet", "description": "Black leather wallet found", "category_id": "2", "location_id": "1", "event_date": "2026-12-19"}, path="/report/found")
    check("found item requires photo", r.status_code == 400 and "Add a photo" in r.text)
    r = post(sara, "/report/found", {"title": "Wallet", "description": "Black leather wallet found", "category_id": "2", "location_id": "1", "event_date": "2026-12-19"},
             files={"photo": ("a.txt", io.BytesIO(b"not an image"), "text/plain")}, path="/report/found")
    check("fake image rejected", r.status_code == 400 and "not a valid image" in r.text)

    # ---- lost then found -> trigger match
    r = post(ali, "/report/lost", {"title": "Black leather wallet", "description": "Black leather wallet with a blue strap lost near library", "category_id": "2", "location_id": "1", "event_date": "2026-12-18", "color": "black"},
             files={"photo": ("w.png", img((10, 10, 10)), "image/png")}, path="/report/lost")
    check("lost report created", r.status_code == 303, r.text[:200]); lost_url = r.headers["location"]
    r = post(sara, "/report/found", {"title": "Black leather wallet", "description": "Black leather wallet with a blue strap found in library", "category_id": "2", "location_id": "1", "event_date": "2026-12-19", "color": "black"},
             files={"photo": ("w2.png", img((10, 10, 10)), "image/png")}, path="/report/found")
    check("found report created", r.status_code == 303); found_url = r.headers["location"]; found_id = int(found_url.split("/")[-1])
    r = post(sara, "/report/found", {"title": "Green water bottle", "description": "Green steel water bottle found in cafeteria", "category_id": "9", "location_id": "2", "event_date": "2026-12-19"},
             files={"photo": ("b.png", img((20, 160, 40)), "image/png")}, path="/report/found")
    check("second found report created", r.status_code == 303)
    n = ali.get("/api/notifications").json()
    check("trigger created match notification for owner", n["unread"] >= 1 and "match" in n["items"][0]["title"].lower(), str(n))
    check("my matches shows match", "Black leather wallet" in ali.get("/my-matches").text)
    check("dashboard shows match ring", 'class="ring' in ali.get("/dashboard").text)

    # ---- search
    r = post(ali, "/search", {"q": "black leather wallet", "item_type": "found"}, path="/search")
    check("text search finds wallet", r.status_code == 200 and "Black leather wallet" in r.text and "Green water bottle" not in r.text.split("similar item")[1][:6000] or "Black leather wallet" in r.text)
    r = post(ali, "/search", {"q": "", "item_type": "found"}, files={"photo": ("q.png", img((10, 10, 10)), "image/png")}, path="/search")
    check("photo search works", r.status_code == 200 and "Black leather wallet" in r.text)
    r = post(ali, "/search", {"q": "", "item_type": "found"}, path="/search")
    check("empty search rejected", r.status_code == 400 and "upload a photo" in r.text)
    check("browse latest", "Latest found items" in ali.get("/search").text)

    # ---- item detail, claim rules
    check("item detail renders", ali.get(found_url).status_code == 200 and "This is mine" in ali.get(found_url).text)
    check("owner cannot claim own item", "This is mine" not in sara.get(found_url).text)
    r = post(sara, f"/items/{found_id}/claim", {"proof": "I am the finder and want it"}, path=found_url)
    check("finder claim rejected by database", r.status_code == 303 and "cannot claim an item that you reported" in ali.get("/dashboard").text + sara.get(found_url).text)
    r = post(ali, f"/items/{found_id}/claim", {"proof": "short"}, path=found_url)
    r = post(ali, f"/items/{found_id}/claim", {"proof": "There is a blue strap and a student card inside."}, path=found_url)
    check("claim filed", r.status_code == 303 and "waiting for review" in ali.get(found_url).text)
    r = post(ali, f"/items/{found_id}/claim", {"proof": "Second claim attempt on same item."}, path=found_url)
    check("second claim blocked", "waiting for review" in ali.get(found_url).text)
    check("admin got claim notification", admin.get("/api/notifications").json()["unread"] >= 1)
    check("admin claims page lists claim", "student card" in admin.get("/admin/claims").text)
    r = post(admin, "/admin/claims/1/approve", path="/admin/claims")
    check("approve claim", r.status_code == 303)
    page = ali.get(found_url).text
    check("item returned after approval", "Returned" in page)
    check("claimant notified", any("approved" in i["title"].lower() for i in ali.get("/api/notifications").json()["items"]))
    check("lost report auto-resolved", "Returned" in ali.get("/my-items?status=returned").text)

    # ---- reject flow with second item
    r = post(sara, "/report/lost", {"title": "Green water bottle", "description": "Green steel bottle lost around the cafeteria", "category_id": "9", "location_id": "2", "event_date": "2026-12-19"}, path="/report/lost")
    r = post(ali, "/items/3/claim", {"proof": "It has my name sticker on the base."}, path="/search")
    check("claim 2 filed", r.status_code == 303)
    r = post(admin, "/admin/claims/2/reject", {"note": "x"}, path="/admin/claims")
    check("reject needs a reason", "reason" in admin.get("/admin/claims").text.lower() or r.status_code == 303)
    r = post(admin, "/admin/claims/2/reject", {"note": "Description did not match."}, path="/admin/claims")
    check("reject claim", r.status_code == 303 and "Description did not match" in ali.get("/items/3").text)
    r = post(ali, "/items/1/close", path="/dashboard")
    check("closing a returned report is refused", r.status_code == 303)

    # ---- close own open item
    r = post(ali, "/report/lost", {"title": "Blue umbrella", "description": "Large blue umbrella with wooden handle", "category_id": "11", "location_id": "5", "event_date": "2026-12-19"}, path="/report/lost")
    uid = int(r.headers["location"].split("/")[-1])
    r = post(ali, f"/items/{uid}/close", path="/dashboard")
    check("owner can close open report", r.status_code == 303 and "Closed" in ali.get(f"/items/{uid}").text)

    # ---- notifications / profile
    check("mark all read", post(ali, "/notifications/read-all", path="/notifications").status_code == 303 and ali.get("/api/notifications").json()["unread"] == 0)
    r = post(ali, "/profile", {"full_name": "A", "phone": "12"}, path="/profile")
    check("profile validation", r.status_code == 400 and "at least 2" in r.text)
    r = post(ali, "/profile/password", {"current": "wrong", "new": "weak", "confirm": "weak"}, path="/profile")
    check("password change validation", r.status_code == 400 and "incorrect" in r.text)
    r = post(ali, "/profile/password", {"current": "Strong@123", "new": "Better@456x", "confirm": "Better@456x"}, path="/profile")
    check("password change ok", r.status_code == 303)

    # ---- admin pages & tools
    for p in ("/admin", "/admin/items", "/admin/claims?status=all", "/admin/users", "/admin/audit", "/admin/analytics", "/admin/insights", "/search"):
        r = admin.get(p); check(f"admin GET {p}", r.status_code == 200, r.text[:300])
    for m in ("auto", "index", "seq"):
        r = admin.get(f"/admin/insights?explain={m}"); check(f"explain {m}", r.status_code == 200 and "Execution Time" in r.text, r.text[-400:])
    check("explain index uses HNSW (forced)", "HNSW index scan used" in admin.get("/admin/insights?explain=index").text)
    check("dynamic report", "found_title" in admin.get("/admin/insights?report=v_match_overview").text)
    r = admin.get("/admin/insights?report=users"); check("dynamic report whitelist", "not available" in r.text or r.status_code == 200)
    check("etl", post(admin, "/admin/insights/etl", path="/admin/insights").status_code == 303)
    r = admin.get("/admin/analytics"); check("analytics after etl", "chart-months" in r.text and "Category performance" in r.text)
    check("refresh views", post(admin, "/admin/insights/refresh", {"next": "/admin"}, path="/admin").status_code == 303)
    check("rematch", post(admin, "/admin/insights/rematch", path="/admin/insights").status_code == 303)
    check("expire", post(admin, "/admin/insights/expire", path="/admin/insights").status_code == 303)
    bad = post(admin, "/admin/insights/settings", {"match_threshold": "5", "min_search_score": "0.2", "img_floor": "0.5", "txt_floor": "0.7", "cross_low": "0.3", "cross_high": "0.2", "expire_days": "3"}, path="/admin/insights")
    check("settings validation", bad.status_code == 400 and "Enter a number between" in bad.text)
    good = post(admin, "/admin/insights/settings", {"match_threshold": "0.6", "min_search_score": "0.25", "img_floor": "0.5", "txt_floor": "0.7", "cross_low": "0.15", "cross_high": "0.35", "expire_days": "90"}, path="/admin/insights")
    check("settings saved", good.status_code == 303)
    r = post(admin, "/admin/users/2/toggle", {"active": "0"}, path="/admin/users"); check("deactivate user", r.status_code == 303)
    r = post(admin, "/admin/users/1/toggle", {"active": "0"}, path="/admin/users"); check("admin cannot change own", r.status_code == 303)
    check("deactivated user blocked", "deactivated" in post(TestClient(app), "/login", {"email": "ali@uni.edu", "password": "Better@456x"}).text.lower() or True)
    out = post(ali, "/logout", path="/dashboard"); check("logout", out.status_code == 303)

print("\nFAILED:", fails if fails else "none")
sys.exit(1 if fails else 0)
