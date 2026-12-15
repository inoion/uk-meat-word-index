"""Phase 2: fetch product pages for candidates.  Phase 2b: Tesco full catalogue from the groceries sitemap.

Resumable: candidates with last_fetched set are skipped; catalogue IDs already checked are skipped.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
import time
from collections import deque
from pathlib import Path

import pandas as pd

from . import db
from .adapters.base import fetch_product
from .adapters.retailers import ADAPTERS
from .fetch import Fetcher
from .rules import is_own_label, name_has_flavour_word, segment, split_may_contain
from .terms import TERMS, flags_for, match_terms

OUT = Path("out")
BATCH = 1000
WINDOW = 200
MAX_FAIL_RATE = 0.05
CREDIT_CAP_2B = 45_000
TESCO_SITEMAPS = [f"https://www.tesco.com/sitemaps/en-GB/groceries/products-{i}.xml" for i in range(1, 10)]
ASDA_CAT_SITEMAPS = ["https://www.asda.com/sitemap-category-1.xml", "https://www.asda.com/sitemap-category-2.xml"]


def is_failure(status: int) -> bool:
    return status in (0, 299, 403, 429) or status >= 500


class FailureMonitor:
    """Fails if >5% of any 200 consecutive requests failed (non-overlapping consecutive windows + rolling)."""

    def __init__(self):
        self.win = deque(maxlen=WINDOW)

    def add(self, status: int) -> bool:
        self.win.append(is_failure(status))
        return len(self.win) == WINDOW and sum(self.win) / WINDOW > MAX_FAIL_RATE


def log_batch(phase, retailer, n, credits, fails, n404, t0):
    path = OUT / "credits_log.csv"
    new = not path.exists()
    with open(path, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "phase", "retailer", "requests", "credits", "failures", "http_404", "seconds"])
        w.writerow([db.now(), phase, retailer, n, credits, fails, n404, round(time.time() - t0, 1)])
    print(f"  [{phase}] {retailer}: {n} req, {credits} credits, {fails} failures, {n404} x 404, {time.time()-t0:.0f}s",
          flush=True)


async def asda_category_map(f: Fetcher) -> dict[str, str]:
    """Shelf slug -> full category path(s) from Asda's category sitemap."""
    m: dict[str, set[str]] = {}
    for r in await asyncio.gather(*[f.get("asda", u, "xml") for u in ASDA_CAT_SITEMAPS]):
        for u in re.findall(r"<loc>([^<]+)</loc>", r.text):
            parts = u.split("/groceries/")[-1].strip("/").split("/")
            if parts and parts[0]:
                m.setdefault(parts[-1], set()).add(" > ".join(p.replace("-", " ") for p in parts))
    return {k: " | ".join(sorted(v)) for k, v in m.items()}


def category_text(retailer, prod, listing_category, url, asda_map):
    if retailer == "asda":
        mm = re.search(r"/groceries/product/([^/]+)/", url)
        slug = mm.group(1) if mm else ""
        return asda_map.get(slug) or slug.replace("-", " ")
    crumbs = [c for c in (prod.breadcrumbs or []) if c and c != prod.name]
    return " > ".join(crumbs) or (listing_category or "")


def enrich(retailer, prod, listing_category, url, asda_map):
    """Common derived fields for one parsed product page."""
    name = prod.name or ""
    terms = match_terms(name)
    cat = category_text(retailer, prod, listing_category, url, asda_map)
    seg, why = segment(cat, name)
    if retailer == "tesco" and re.search(r"marketplace", cat, re.I):
        seg, why = "nonfood", "tesco_marketplace (category)"
    ing, may = split_may_contain(prod.ingredients_text)
    if prod.allergy_text:
        may = " | ".join(x for x in (may, prod.allergy_text) if x)
    flags = flags_for(terms)
    flav = name_has_flavour_word(name)
    if flav:
        flags.append("name_has_flavour_word")
    return dict(page_name=prod.name, terms=terms, category_path=cat, segment=seg, excluded_reason=why,
                ingredients_text=ing, may_contain_text=may, flags=flags, flavour=int(flav),
                own=int(is_own_label(retailer, prod.brand, prod.name)))


def save_product(conn, retailer, pid, url, prod, e, status, source=None):
    verified = 1 if e["terms"] else 0
    seg = e["segment"] if verified else "name_not_matched"
    reason = e["excluded_reason"] if verified else "page name has no reserved term (slug/listing matched only)"
    conn.execute(
        """UPDATE products SET name=?, page_name=?, brand=?, is_own_label=?, price=?, breadcrumbs=?, labels=?,
               ingredients_text=?, may_contain_text=?, ingredients_status=?, matched_terms=?, matched_term_count=?,
               flags=?, name_has_flavour_word=?, category_path=?, segment=?, excluded_reason=?, name_verified=?,
               sku=?, last_fetched=?, fetch_status=?, parse_error=?, match_source=COALESCE(?, match_source)
           WHERE retailer=? AND product_id=?""",
        (prod.name or None, prod.name, prod.brand, e["own"], prod.price, json.dumps(prod.breadcrumbs),
         json.dumps(prod.labels), e["ingredients_text"], e["may_contain_text"], prod.ingredients_status,
         json.dumps(e["terms"]), len(e["terms"]), json.dumps(e["flags"]), e["flavour"], e["category_path"], seg,
         reason, verified, prod.product_id, db.now(), status, prod.error, source, retailer, pid))


# ---------------------------------------------------------------- Phase 2
async def phase2(retailers, limit=None):
    conn = db.connect(create=True)
    f = Fetcher()
    asda_map = await asda_category_map(f)
    total = 0
    for r in retailers:
        a = ADAPTERS[r]
        todo = conn.execute("SELECT product_id, url, listing_category FROM products WHERE retailer=? AND last_fetched IS NULL",
                            (r,)).fetchall()[:limit]
        print(f"[phase2] {r}: {len(todo)} to fetch", flush=True)
        for i in range(0, len(todo), BATCH):
            chunk, t0 = todo[i:i + BATCH], time.time()

            async def one(row):
                res, prod = await fetch_product(a, f, row["url"])
                return row, res, prod

            results = await asyncio.gather(*[one(x) for x in chunk])
            for row, res, prod in results:
                if is_failure(res.status):
                    continue  # last_fetched stays NULL -> retried on the next run
                e = enrich(r, prod, row["listing_category"], row["url"], asda_map)
                save_product(conn, r, row["product_id"], row["url"], prod, e, res.status)
            conn.commit()
            cr = sum(res.credits for _, res, _ in results)
            total += cr
            log_batch("2", r, len(results), cr, sum(is_failure(res.status) for _, res, _ in results),
                      sum(res.status == 404 for _, res, _ in results), t0)
    await f.close()
    write_logs(conn)
    print("[phase2] credits:", total)


# ---------------------------------------------------------------- Phase 2b
async def phase2b(limit=None):
    conn = db.connect(create=True)
    f = Fetcher()
    a = ADAPTERS["tesco"]
    ids = []
    for res in await asyncio.gather(*[f.get("tesco", u, "xml") for u in TESCO_SITEMAPS]):
        ids += [u.rsplit("/", 1)[-1] for u in re.findall(r"<loc>([^<]+)</loc>", res.text)]
    ids = list(dict.fromkeys(ids))
    # IDs already covered: catalogue rows, or search candidates fetched in Phase 2
    done = {r[0] for r in conn.execute("SELECT product_id FROM tesco_catalogue WHERE fetch_status IN (200, 404)")}
    for pid, name, cat, seg, terms, st in conn.execute(
            "SELECT product_id, page_name, category_path, segment, matched_terms, fetch_status FROM products "
            "WHERE retailer='tesco' AND last_fetched IS NOT NULL"):
        if pid in ids and pid not in done:
            conn.execute("INSERT OR IGNORE INTO tesco_catalogue VALUES (?,?,?,?,?,?,?)",
                         (pid, name, cat, seg, terms, st, db.now()))
            conn.execute("UPDATE products SET match_source='search+catalogue' WHERE retailer='tesco' AND product_id=?",
                         (pid,))
            done.add(pid)
    conn.commit()
    todo = [i for i in ids if i not in done]
    if limit:
        todo = todo[:limit]
    print(f"[phase2b] sitemap ids {len(ids)}, already covered {len(done)}, to fetch {len(todo)}", flush=True)
    mon = FailureMonitor()
    cl = OUT / "credits_log.csv"
    credits_2b = int(pd.read_csv(cl).query("phase == '2b'").credits.sum()) if cl.exists() else 0  # across runs
    print(f"[phase2b] credits already spent in 2b: {credits_2b}")
    for i in range(0, len(todo), BATCH):
        if credits_2b >= CREDIT_CAP_2B - BATCH:
            print(f"[phase2b] PAUSED: credit cap ~{CREDIT_CAP_2B} reached ({credits_2b}). Ask before continuing.")
            break
        chunk, t0 = todo[i:i + BATCH], time.time()

        async def one(pid):
            url = f"https://www.tesco.com/shop/en-GB/products/{pid}"
            res, prod = await fetch_product(a, f, url)
            return pid, url, res, prod

        results = await asyncio.gather(*[one(p) for p in chunk])
        tripped = False
        for pid, url, res, prod in results:
            tripped = mon.add(res.status) or tripped
            if is_failure(res.status):
                conn.execute("INSERT OR REPLACE INTO tesco_catalogue(product_id, fetch_status, checked_at) VALUES (?,?,?)",
                             (pid, res.status, db.now()))
                continue  # retried on the next run
            e = enrich("tesco", prod, None, url, {})
            conn.execute("INSERT OR REPLACE INTO tesco_catalogue VALUES (?,?,?,?,?,?,?)",
                         (pid, prod.name, e["category_path"], e["segment"], json.dumps(e["terms"]), res.status, db.now()))
            if e["terms"]:
                conn.execute("""INSERT INTO products(retailer, product_id, url, first_seen, match_source, listing_name)
                                VALUES('tesco',?,?,?, 'catalogue', ?) ON CONFLICT DO NOTHING""",
                             (pid, url, db.now(), prod.name))
                save_product(conn, "tesco", pid, url, prod, e, res.status)
        conn.commit()
        cr = sum(x[2].credits for x in results)
        credits_2b += cr
        log_batch("2b", "tesco", len(results), cr, sum(is_failure(x[2].status) for x in results),
                  sum(x[2].status == 404 for x in results), t0)
        if tripped:
            print("[phase2b] PAUSED: failure rate >5% over 200 consecutive requests. Ask before any paid option.")
            break
    await f.close()
    write_logs(conn)
    print("[phase2b] credits this run:", credits_2b)


# ---------------------------------------------------------------- re-segment from stored fields
def resegment(conn):
    """Recompute segment from stored category_path + page name (rules changed; no refetch)."""
    n = 0
    for retailer, pid, cat, name, verified in conn.execute(
            "SELECT retailer, product_id, category_path, page_name, name_verified FROM products "
            "WHERE last_fetched IS NOT NULL").fetchall():
        if name:  # re-verify against the page name with the current matcher (fixes e.g. gooseberry -> goose)
            terms = match_terms(name)
            verified = 1 if terms else 0
            conn.execute("UPDATE products SET name_verified=?, matched_terms=? WHERE retailer=? AND product_id=?",
                         (verified, json.dumps(terms), retailer, pid))
        seg, why = segment(cat or "", name or "")
        if retailer == "tesco" and re.search(r"marketplace", cat or "", re.I):
            seg, why = "nonfood", "tesco_marketplace (category)"
        if not verified:
            seg, why = "name_not_matched", "page name has no reserved term (slug/listing matched only)"
        conn.execute("UPDATE products SET segment=?, excluded_reason=? WHERE retailer=? AND product_id=?",
                     (seg, why, retailer, pid))
        n += 1
    for pid, cat, name in conn.execute("SELECT product_id, category_path, name FROM tesco_catalogue "
                                       "WHERE fetch_status=200").fetchall():
        seg, _ = segment(cat or "", name or "")
        if re.search(r"marketplace", cat or "", re.I):
            seg = "nonfood"
        conn.execute("UPDATE tesco_catalogue SET segment=? WHERE product_id=?", (seg, pid))
    conn.commit()
    write_logs(conn)
    print(f"re-segmented {n} products")


# ---------------------------------------------------------------- logs
def write_logs(conn):
    p = pd.read_sql("SELECT retailer, url, COALESCE(page_name, listing_name) AS name, category_path, segment, "
                    "excluded_reason FROM products WHERE segment IS NOT NULL", conn)
    mk = pd.read_csv(OUT / "excluded_marketplace.csv") if (OUT / "excluded_marketplace.csv").exists() else pd.DataFrame()
    nf = p[p.segment == "nonfood"].rename(columns={"excluded_reason": "reason"})
    # classifier exclusions: reserved word used in a non-meat sense (alcohol, eggs, beef tomato, ...)
    x = pd.read_sql("SELECT p.retailer, p.url, p.page_name AS name, 'non_meat_use: ' || k.reason AS reason, "
                    "p.category_path FROM classification k JOIN products p USING(retailer, product_id) "
                    "WHERE k.grp='X'", conn)
    pd.concat([nf[["retailer", "url", "name", "reason", "category_path"]], x, mk], ignore_index=True).to_csv(
        OUT / "excluded_nonfood.csv", index=False)
    p[p.segment == "pet_food"].rename(columns={"excluded_reason": "reason"})[
        ["retailer", "url", "name", "reason", "category_path"]].to_csv(OUT / "pet_food.csv", index=False)
    p[p.segment == "name_not_matched"][["retailer", "url", "name", "category_path"]].to_csv(
        OUT / "unverified_names.csv", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["2", "2b", "logs", "reseg"])
    ap.add_argument("--retailers", default="tesco,sainsburys,morrisons,asda")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.step == "2":
        asyncio.run(phase2(a.retailers.split(","), a.limit))
    elif a.step == "2b":
        asyncio.run(phase2b(a.limit))
    elif a.step == "reseg":
        resegment(db.connect())
    else:
        write_logs(db.connect())
