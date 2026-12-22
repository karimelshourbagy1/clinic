# -*- coding: utf-8 -*-
"""Crawl the Al-Abdellatif Tarshouby public catalog and match it to the Clinic OS pharmacy list.

Usage:
  python sync_pharmacy.py --app <index.html> --out <pharmacy-prices.json> [--cache <raw.json>] [--delay 0.2]

The storefront exposes a public JSON search endpoint used by its own Angular client.
We crawl it politely (24 items/page, small delay), then match names conservatively:
exact normalized name, or a very close fuzzy match with identical numeric tokens.
"""
import argparse
import json
import os
import re
import time
import urllib.request
from difflib import SequenceMatcher

API = "https://api.alabdellatif-tarshouby.com/api/customer/products/search?enable_search_side_filters=1"
HEAD = {
    "accept": "application/json", "content-type": "application/json",
    "origin": "https://alabdellatif-tarshouby.com", "referer": "https://alabdellatif-tarshouby.com/",
    "lang": "2", "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36",
}
BODY = {
    "q": "", "search": "", "brand_ids": [], "sub_categories": [], "sub_categories_slugs": [], "categories": [],
    "category_id": "", "category_slug": "", "price_from": None, "price_to": None, "page": 1, "page_size": "24",
    "sort": "", "attributes_ids": [], "vendor_ids": [], "options_values_ids": [], "group_id": [], "group_slugs": [],
    "list_ids": [], "list_slugs": [], "tags_slugs": [], "promotions": False, "in_stock": "", "disable_count": 0,
    "slug": [], "brand_slugs": [],
}


def post(page):
    body = dict(BODY, page=page)
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers=HEAD, method="POST")
    return json.loads(urllib.request.urlopen(req, timeout=90).read())


def crawl(delay):
    first = post(1)
    total = first["data"].get("total") or 0
    products = list(first["data"].get("products") or [])
    pages = int((total + 23) // 24)
    print("total:", total, "pages:", pages, flush=True)
    for page in range(2, pages + 1):
        j = post(page)
        batch = j["data"].get("products") or []
        if not batch:
            break
        products.extend(batch)
        if page % 10 == 0:
            print("  page", page, "items", len(products), flush=True)
        time.sleep(delay)
    return total, products


def norm(s):
    s = str(s or "").lower()
    s = re.sub(r"[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    s = re.sub(r"[^0-9a-z\u0600-\u06ff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def nums(s):
    return sorted(re.findall(r"\d+(?:\.\d+)?", str(s or "")))


def extract_ph(path):
    s = open(path, encoding="utf-8", errors="replace").read()
    i = s.index("var PH=[")
    j = s.index("];", i)
    return json.loads(s[i + len("var PH="):j + 1])


def variants(products):
    out = []
    for p in products:
        for v in (p.get("product_variants") or []):
            price = v.get("discount_price") if v.get("discount_price") not in (None, 0) else v.get("price")
            if price in (None, 0):
                continue
            name = v.get("name_en") or p.get("name_en") or v.get("name") or p.get("name")
            out.append({
                "name": name, "name_ar": v.get("name_ar") or p.get("name_ar"),
                "price": float(price), "in_stock": bool(p.get("in_stock")),
                "stock": v.get("stock") if v.get("stock") is not None else p.get("stock"),
                "brand": (p.get("brand") or {}).get("name_en") or (p.get("brand") or {}).get("name"),
            })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="index.html")
    ap.add_argument("--out", default="pharmacy-prices.json")
    ap.add_argument("--cache", default="")
    ap.add_argument("--delay", type=float, default=0.2)
    ap.add_argument("--skip-crawl", action="store_true")
    args = ap.parse_args()

    if args.skip_crawl and args.cache and os.path.exists(args.cache):
        products = json.load(open(args.cache, encoding="utf-8"))
        total = len(products)
    else:
        total, products = crawl(args.delay)
        if args.cache:
            json.dump(products, open(args.cache, "w", encoding="utf-8"), ensure_ascii=False)
    vs = variants(products)
    print("catalog products:", total, "| sellable variants:", len(vs), flush=True)

    ph = extract_ph(args.app)
    by_norm = {}
    for row in ph:
        by_norm.setdefault(norm(row[0]), []).append(row)

    items = {}
    matched = 0
    for v in vs:
        n = norm(v["name"])
        row = None
        if n in by_norm:
            row = by_norm[n][0]
        else:
            best, score = None, 0.0
            for cand, rows in by_norm.items():
                if abs(len(cand) - len(n)) > 18:
                    continue
                if nums(cand) != nums(n):
                    continue
                r = SequenceMatcher(None, n, cand).ratio()
                if r > score:
                    score, best = r, rows[0]
            if best is not None and score >= 0.93:
                row = best
        if row is None:
            continue
        matched += 1
        key = row[0]
        prev = items.get(key)
        # keep the cheapest current variant for the same product name
        if prev is None or v["price"] < prev["pr"]:
            items[key] = {"pr": round(v["price"], 2), "fl": 0 if v["in_stock"] else 1}

    payload = {
        "date": time.strftime("%Y-%m-%d"),
        "source": "https://alabdellatif-tarshouby.com",
        "items": items,
    }
    json.dump(payload, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("matched:", matched, "| unique app products updated:", len(items), "| ->", args.out, flush=True)


if __name__ == "__main__":
    main()
