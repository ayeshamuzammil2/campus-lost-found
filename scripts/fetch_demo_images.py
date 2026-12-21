"""Download real, freely licensed photos for the demo reports from Wikimedia Commons.

    python scripts/fetch_demo_images.py

Photos are saved in scripts/demo_images/<name>.jpg. Files that already exist are kept, so you can
also put your own photos in that folder (same file names) and the script will not overwrite them.
Needs an internet connection. Afterwards run:  python scripts/seed_demo.py --reset
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "CampusFinderDemo/1.0 (university project; demo photo downloader)"}
OUT = Path(__file__).resolve().parent / "demo_images"

# file name -> search words used on Wikimedia Commons
PHOTOS = {
    "black-leather-wallet": "black leather wallet",
    "dark-brown-purse": "brown leather purse",
    "silver-iphone-13": "iPhone 13 silver",
    "apple-smartphone": "iPhone clear case",
    "blue-laptop-backpack": "blue backpack",
    "navy-rucksack": "navy rucksack",
    "green-steel-bottle": "green stainless steel water bottle",
    "car-keys-red": "car key keychain",
    "scientific-calculator": "Casio scientific calculator",
    "grey-hoodie": "grey hoodie",
    "student-id-card": "student ID card lanyard",
}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def find_photo_url(query: str) -> str | None:
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
        "gsrsearch": f"{query} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|mime|size", "iiurlwidth": 900,
    }
    data = json.loads(get(API + "?" + urllib.parse.urlencode(params)))
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 999))
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        if info.get("mime") == "image/jpeg" and info.get("width", 0) >= 600 and info.get("height", 0) >= 400:
            return info.get("thumburl") or info.get("url")
    return None


def main() -> None:
    OUT.mkdir(exist_ok=True)
    ok = 0
    for name, query in PHOTOS.items():
        target = OUT / f"{name}.jpg"
        if target.exists():
            print(f"[keep] {name}.jpg already exists")
            ok += 1
            continue
        try:
            url = find_photo_url(query)
            if not url:
                print(f"[miss] {name}: nothing found for '{query}'. Add scripts/demo_images/{name}.jpg yourself.")
                continue
            target.write_bytes(get(url))
            print(f"[ok]   {name}.jpg")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[fail] {name}: {exc}")
        time.sleep(1.5)
    print(f"\n{ok}/{len(PHOTOS)} photos ready in {OUT}")
    print("Open the folder and delete any photo that looks wrong, then add your own with the same file name.")
    if ok < len(PHOTOS):
        sys.exit(1)


if __name__ == "__main__":
    main()