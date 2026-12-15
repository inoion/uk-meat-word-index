"""Phase 1: search sweep (Tesco, Sainsbury's) and sitemap matching (Sainsbury's, Morrisons, Asda).

Output: candidate rows in `products` (name = listing name / slug text, name_verified = 0).
Phase 2 re-verifies each match against the product name on the fetched page.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re

from . import db
from .adapters.base import search
from .adapters.retailers import ADAPTERS, Asda, Morrisons
from .fetch import Fetcher
from .terms import SEARCH_QUERIES, TERMS, flags_for, match_terms

MAX_PAGES = 50
SAINSBURYS_SITEMAPS = [f"https://www.sainsburys.co.uk/product-sitemap/{i}.xml" for i in range(1, 168)]


class Store:
    """Collects candidates per retailer, deduped by product id (or slug for Sainsbury's)."""

    def __init__(self):
        self.rows: dict[tuple[str, str], dict] = {}
        self.excluded: dict[tuple[str, str], dict] = {}

    def add(self, retailer, key, url, name, source, category=None):
        terms = match_terms(name)
        if not terms:
            return False
        k = (retailer, key)
        r = self.rows.get(k)
        if r is None:
            self.rows[k] = dict(retailer=retailer, product_id=key, url=url, listing_name=name,
                                listing_category=category, sources={source}, terms=set(terms))
        else:
            r["sources"].add(source)
            r["terms"].update(terms)
            if source == "search":  # search gives the real product name; prefer it over a slug
                r["listing_name"], r["url"] = name, url
            r["listing_category"] = r["listing_category"] or category
        return True


async def sweep_search(f: Fetcher, store: Store, retailer: str, conn):
    a = ADAPTERS[retailer]

    async def one_query(term, q):
        for page in range(1, MAX_PAGES + 1):
            res, ls, meta = await search(a, f, q, page)
            if res is None:
                return
            n = 0
            for l in ls:
                key = _key(retailer, l)
                n += term in match_terms(l.name)  # stop rule: any tile (incl. Marketplace) matching the term
                if l.extra.get("marketplace"):
                    if match_terms(l.name):
                        store.excluded[(retailer, key)] = dict(
                            retailer=retailer, url=l.url, name=l.name,
                            reason="tesco_marketplace: third-party seller, not the supermarket range")
                    continue
                cat = " > ".join(l.extra.get("categories") or l.extra.get("breadcrumbs") or []) or None
                store.add(retailer, key, _canon_url(retailer, l.url), l.name, "search", cat)
            stop = None
            if meta.get("error") and res.status != 404:
                stop = f"error: {meta['error']}"
            elif res.status == 404:
                stop = "404 (no results / past last page)"
            elif not ls:
                stop = "empty page"
            elif n == 0:
                stop = "no name matches on page"
            elif not meta.get("has_next", True):
                stop = "last page"
            elif page == MAX_PAGES:
                stop = "max depth"
            conn.execute("INSERT INTO search_log VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (retailer, term, q, page, res.url, len(ls), n, meta.get("total"), stop, db.now()))
            conn.commit()
            if stop:
                return

    await asyncio.gather(*[one_query(t, q) for t in TERMS for q in SEARCH_QUERIES[t]])


def _slug(url: str) -> str:
    return url.rstrip("/").split("/")[-1]


def _key(retailer, listing):
    # Sainsbury's sitemap URLs carry no product id; slug is the shared key between search and sitemap.
    return _slug(listing.url) if retailer == "sainsburys" else listing.product_id


def _canon_url(retailer, url):
    if retailer == "sainsburys":
        return f"https://www.sainsburys.co.uk/gol-ui/product/{_slug(url)}"
    return url


async def sweep_sitemaps(f: Fetcher, store: Store, retailer: str):
    if retailer == "morrisons":
        urls, parse = [Morrisons.SITEMAP], Morrisons.parse_sitemap
    elif retailer == "asda":
        urls, parse = Asda.SITEMAPS, Asda.parse_sitemap
    elif retailer == "sainsburys":
        urls, parse = SAINSBURYS_SITEMAPS, None
    else:
        return 0
    rs = await asyncio.gather(*[f.get(retailer, u, "xml") for u in urls])
    bad = [r.url for r in rs if r.status != 200]
    if bad:
        print(f"  ! {retailer}: {len(bad)} sitemap files failed")
    seen = set()
    for r in rs:
        if r.status != 200:
            continue
        if parse is None:
            for u in re.findall(r"<loc>([^<]+)</loc>", r.text):
                s = _slug(u)
                if s in seen:
                    continue
                seen.add(s)
                store.add(retailer, s, _canon_url(retailer, u), s.replace("-", " "), "sitemap")
        else:
            for l in parse(r.text):
                if l.product_id in seen:
                    continue
                seen.add(l.product_id)
                cat = l.extra.get("category_slug")
                store.add(retailer, l.product_id, l.url, l.name, "sitemap", cat.replace("-", " ") if cat else None)
    return len(seen)


async def main(retailers):
    conn = db.connect(create=True)
    f = Fetcher()
    store = Store()
    catalogue = {}
    for r in retailers:
        print(f"[{r}]")
        if r in ("tesco", "sainsburys"):
            await sweep_search(f, store, r, conn)
        if r in ("sainsburys", "morrisons", "asda"):
            catalogue[r] = await sweep_sitemaps(f, store, r)
    await f.close()
    now = db.now()
    for row in store.rows.values():
        terms = [t for t in TERMS if t in row["terms"]]
        conn.execute(
            """INSERT INTO products(retailer, product_id, url, name, matched_terms, matched_term_count, flags,
                   first_seen, match_source, listing_name, listing_category, listing_terms, name_verified)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0)
               ON CONFLICT(retailer, product_id) DO UPDATE SET
                   url=excluded.url, match_source=excluded.match_source, listing_name=excluded.listing_name,
                   listing_category=excluded.listing_category, listing_terms=excluded.listing_terms""",
            (row["retailer"], row["product_id"], row["url"], row["listing_name"], json.dumps(terms), len(terms),
             json.dumps(flags_for(terms)), now, "+".join(sorted(row["sources"])), row["listing_name"],
             row["listing_category"], json.dumps(terms)))
    conn.commit()
    import os
    old = json.load(open("out/sitemap_catalogue_sizes.json")) if os.path.exists("out/sitemap_catalogue_sizes.json") else {}
    json.dump({**old, **catalogue}, open("out/sitemap_catalogue_sizes.json", "w"), indent=1)
    import pandas as pd
    pd.DataFrame(list(store.excluded.values()), columns=["retailer", "url", "name", "reason"]).to_csv(
        "out/excluded_marketplace.csv", index=False)  # merged into excluded_nonfood.csv by Phase 2
    print("excluded (marketplace):", len(store.excluded))
    print("candidates:", len(store.rows), "| sitemap catalogue sizes:", catalogue)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--retailers", default="tesco,sainsburys,morrisons,asda")
    asyncio.run(main(ap.parse_args().retailers.split(",")))
