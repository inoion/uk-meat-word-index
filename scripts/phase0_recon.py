"""Phase 0 recon: 3 terms x 4 retailers, 5 product pages per term per retailer."""
import asyncio, json, random, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd
from umwi.fetch import Fetcher
from umwi.terms import match_terms
from umwi.adapters.base import search, fetch_product
from umwi.adapters.retailers import ADAPTERS, Asda, Morrisons

TERMS = ["bacon", "chicken", "wing"]
OUT = Path("out"); OUT.mkdir(exist_ok=True)
PLANT = re.compile(r"vegan|vegetarian|meat[ -]?free|plant|quorn|\bthis\b|vivera|la vie|richmond meat|squeaky|no[- ]?(bacon|chicken)", re.I)
FLAV = re.compile(r"crisp|noodle|stock|flavour|sauce|gravy|snack|seasoning|soup|rings|puffs", re.I)

def pick(listings, n=5, seed=1):
    rnd = random.Random(seed); ls = list(listings); rnd.shuffle(ls)
    out = []
    for rx in (PLANT, FLAV):
        for l in ls:
            if rx.search(l.name) and l not in out: out.append(l); break
    for l in ls:
        if len(out) >= n: break
        if l not in out: out.append(l)
    return out[:n]

async def main():
    f = Fetcher(150)
    search_rows, chosen = [], []
    # --- Tesco & Sainsbury's: search page 1 (+ page 2 for Tesco to check pagination)
    for r in ("tesco", "sainsburys"):
        a = ADAPTERS[r]
        for t in TERMS:
            res, ls, meta = await search(a, f, t, 1)
            matched = [l for l in ls if t in match_terms(l.name)]
            row = dict(retailer=r, term=t, source="search p1", status=res.status if res else None,
                       results=len(ls), name_matches=len(matched), total_reported=meta.get("total"),
                       has_next=meta.get("has_next"), error=meta.get("error"))
            if r == "tesco":
                _, ls2, _ = await search(a, f, t, 2)
                row["p2_results"] = len(ls2); row["p2_new_ids"] = len({l.product_id for l in ls2} - {l.product_id for l in ls})
                row["p2_name_matches"] = sum(t in match_terms(l.name) for l in ls2)
            search_rows.append(row)
            chosen += [(r, t, l) for l in pick(matched)]
    # --- Morrisons: search SSR (for comparison) + sitemap slugs (discovery)
    a = ADAPTERS["morrisons"]
    sm = await f.get("morrisons", Morrisons.SITEMAP, "xml")
    m_all = Morrisons.parse_sitemap(sm.text)
    for t in TERMS:
        res, ls, meta = await search(a, f, t, 1)
        sm_matched = [l for l in m_all if t in match_terms(l.name)]
        search_rows.append(dict(retailer="morrisons", term=t, source="search SSR / sitemap", status=res.status,
                                results=len(ls), name_matches=sum(t in match_terms(l.name) for l in ls),
                                total_reported=meta.get("total"), sitemap_slug_matches=len(sm_matched),
                                sitemap_total=len(m_all)))
        chosen += [("morrisons", t, l) for l in pick(sm_matched)]
    # --- Asda: product sitemaps
    smr = await asyncio.gather(*[f.get("asda", u, "xml") for u in Asda.SITEMAPS])
    a_all = [l for r_ in smr if r_.status == 200 for l in Asda.parse_sitemap(r_.text)]
    for t in TERMS:
        sm_matched = [l for l in a_all if t in match_terms(l.name)]
        search_rows.append(dict(retailer="asda", term=t, source="sitemap", status=200,
                                sitemap_slug_matches=len(sm_matched), sitemap_total=len(a_all),
                                sitemap_files_ok=sum(r_.status == 200 for r_ in smr)))
        chosen += [("asda", t, l) for l in pick(sm_matched)]
    # --- product pages
    async def one(r, t, l):
        res, p = await fetch_product(ADAPTERS[r], f, ADAPTERS[r].product_url(l))
        return dict(retailer=r, term=t, url=p.url, http=res.status, listing_name=l.name, name=p.name, brand=p.brand,
                    price=p.price, breadcrumbs=" > ".join(p.breadcrumbs or l.extra.get("breadcrumbs", []) or l.extra.get("categories", []) or []),
                    labels="; ".join(p.labels), ingredients_status=p.ingredients_status,
                    ingredients=(p.ingredients_text or "")[:300], error=p.error, credits=res.credits, cached=res.from_cache)
    prows = await asyncio.gather(*[one(*c) for c in chosen])
    await f.close()
    pd.DataFrame(search_rows).to_csv(OUT / "phase0_search.csv", index=False)
    pd.DataFrame(prows).to_csv(OUT / "phase0_products.csv", index=False)
    print(pd.DataFrame(search_rows).to_string())
    df = pd.DataFrame(prows)
    print(df.groupby("retailer").agg(pages=("url", "size"), http200=("http", lambda s: (s == 200).sum()),
          ing_ok=("ingredients_status", lambda s: (s == "ok").sum()),
          name_ok=("name", lambda s: s.notna().sum()), brand_ok=("brand", lambda s: s.notna().sum()),
          price_ok=("price", lambda s: s.notna().sum()), crumbs_ok=("breadcrumbs", lambda s: (s != "").sum()),
          labels_found=("labels", lambda s: (s != "").sum())).to_string())

asyncio.run(main())
