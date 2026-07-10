from __future__ import annotations

import hashlib
import io
import json
import re
import urllib.parse
from pathlib import Path

import imagehash
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageOps
from playwright.sync_api import sync_playwright

SOURCES = [
    ("boredpanda_funny_worst", "https://www.boredpanda.com/funny-worst-tattoo-fails/"),
    ("inked_100_worst", "https://inkedmag.com/original-news/100-worst-tattoo-fails"),
    ("knowyourmeme_terrible", "https://trending.knowyourmeme.com/editorials/collections/26-photos-of-terrible-tattoo-fails"),
    ("boredpanda_bad_pics", "https://www.boredpanda.com/bad-tattoos-pics/"),
]
OUT = Path("out")
IMGDIR = OUT / "images"
RAW = OUT / "raw-pages"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/150 Safari/537.36"


def clean_url(value: str, base: str) -> str | None:
    if not value:
        return None
    value = value.strip().replace("\\/", "/").replace("&amp;", "&")
    if value.startswith("//"):
        value = "https:" + value
    value = urllib.parse.urljoin(base, value)
    if not value.startswith(("http://", "https://")):
        return None
    low = value.lower()
    if any(x in low for x in ("avatar", "logo", "icon", "sprite", "emoji", "tracking", "pixel", "adsystem", "doubleclick")):
        return None
    return value


def extract_candidates(html: str, base: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, str] = {}
    attrs = ("src", "data-src", "data-lazy-src", "data-original", "data-image", "data-url")
    for img in soup.find_all("img"):
        caption = " ".join(filter(None, [img.get("alt", ""), img.get("title", "")])).strip()
        for attr in attrs:
            u = clean_url(img.get(attr, ""), base)
            if u:
                found.setdefault(u, caption)
        for attr in ("srcset", "data-srcset"):
            srcset = img.get(attr, "")
            choices = []
            for bit in srcset.split(","):
                parts = bit.strip().split()
                if parts:
                    u = clean_url(parts[0], base)
                    if u:
                        width = 0
                        if len(parts) > 1 and parts[1].endswith("w"):
                            try: width = int(parts[1][:-1])
                            except ValueError: pass
                        choices.append((width, u))
            if choices:
                found.setdefault(max(choices)[1], caption)
    # Catch image URLs embedded in JSON/script blobs.
    pattern = r'https?:\\?/\\?/[^"\'<> ]+?\.(?:jpe?g|png|webp)(?:\?[^"\'<> ]*)?'
    for raw in re.findall(pattern, html, flags=re.I):
        u = clean_url(raw, base)
        if u:
            found.setdefault(u, "")
    return list(found.items())


def fetch_pages() -> list[dict]:
    RAW.mkdir(parents=True, exist_ok=True)
    pages = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent=UA, viewport={"width": 1440, "height": 1200})
        for source_id, url in SOURCES:
            page = context.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
                for _ in range(18):
                    page.mouse.wheel(0, 1800)
                    page.wait_for_timeout(700)
                html = page.content()
                (RAW / f"{source_id}.html").write_text(html, encoding="utf-8")
                pages.append({"source_id": source_id, "page_url": url, "html": html})
                print(source_id, "html", len(html))
            except Exception as exc:
                print("PAGE ERROR", source_id, exc)
            finally:
                page.close()
        browser.close()
    return pages


def download_image(session: requests.Session, url: str) -> tuple[bytes, Image.Image] | None:
    try:
        r = session.get(url, timeout=30, headers={"User-Agent": UA, "Referer": urllib.parse.urlsplit(url)._replace(path="/", query="", fragment="").geturl()})
        r.raise_for_status()
        if len(r.content) < 12000 or len(r.content) > 20_000_000:
            return None
        im = Image.open(io.BytesIO(r.content))
        im.load()
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        if w < 320 or h < 320 or w * h < 180_000:
            return None
        ratio = max(w / h, h / w)
        if ratio > 4.2:
            return None
        return r.content, im
    except Exception:
        return None


def make_sheets(records: list[dict]) -> None:
    sheet_dir = OUT / "contact-sheets"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    cell_w, cell_h, cols, rows = 320, 380, 4, 4
    for start in range(0, len(records), cols * rows):
        batch = records[start:start + cols * rows]
        canvas = Image.new("RGB", (cell_w * cols, cell_h * rows), "white")
        draw = ImageDraw.Draw(canvas)
        for j, rec in enumerate(batch):
            im = Image.open(IMGDIR / rec["filename"]).convert("RGB")
            thumb = ImageOps.contain(im, (cell_w - 16, cell_h - 54))
            x = (j % cols) * cell_w + (cell_w - thumb.width) // 2
            y = (j // cols) * cell_h + 8
            canvas.paste(thumb, (x, y))
            draw.text(((j % cols) * cell_w + 8, (j // cols) * cell_h + cell_h - 38), f'{rec["id"]}  {rec["source_id"]}', fill="black")
        canvas.save(sheet_dir / f"sheet-{start // (cols * rows) + 1:03d}.jpg", quality=88)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    IMGDIR.mkdir(parents=True, exist_ok=True)
    pages = fetch_pages()
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
    exact_seen: set[str] = set()
    phashes: list[imagehash.ImageHash] = []
    records: list[dict] = []
    attempted: set[str] = set()
    for page in pages:
        candidates = extract_candidates(page["html"], page["page_url"])
        print(page["source_id"], "candidates", len(candidates))
        for url, caption in candidates:
            if url in attempted:
                continue
            attempted.add(url)
            result = download_image(session, url)
            if not result:
                continue
            raw, im = result
            sha = hashlib.sha256(raw).hexdigest()
            if sha in exact_seen:
                continue
            ph = imagehash.phash(im)
            if any(ph - old <= 4 for old in phashes):
                continue
            exact_seen.add(sha)
            phashes.append(ph)
            idx = len(records) + 1
            filename = f"tattoo-{idx:04d}.jpg"
            im.save(IMGDIR / filename, "JPEG", quality=94, optimize=True)
            records.append({
                "id": f"tattoo-{idx:04d}",
                "filename": filename,
                "title": "",
                "funny_score": None,
                "fail_score": None,
                "source_id": page["source_id"],
                "source_page": page["page_url"],
                "source_image_url": url,
                "source_caption": caption[:500],
                "width": im.width,
                "height": im.height,
                "sha256_source": sha,
                "phash": str(ph),
                "review_status": "pending_manual_review"
            })
    make_sheets(records)
    payload = {
        "schema_version": 1,
        "description": "Downloaded candidate photos from public bad-tattoo collection pages. Ratings and titles require manual visual review.",
        "score_scale": {"funny_score": "1-10", "fail_score": "1-10"},
        "image_count": len(records),
        "sources": [{"id": s, "url": u} for s, u in SOURCES],
        "images": records
    }
    (OUT / "metadata.pending.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE", len(records))


if __name__ == "__main__":
    main()
