"""Share of each retailer's FOOD catalogue that uses a reserved meat word in the product name.

Denominators (food products only):
  - Tesco:  full groceries sitemap, every page fetched in Phase 2b, segment from page breadcrumbs.
  - Asda:   full product sitemaps; category = shelf slug mapped through Asda's category sitemap; segment rules
            applied to that category + the slug name (no page fetch needed for non-matching products).
  - Morrisons: no food-only denominator (product sitemap has no category; category pages cap totals at 300).
               No share of range is reported; only the A/B1/C split.
  - Sainsbury's: search-based coverage, no catalogue denominator (product sitemap covers ~1/3 of range).
"""
import asyncio
import json
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from umwi.adapters.retailers import Asda  # noqa: E402
from umwi.fetch import Fetcher  # noqa: E402
from umwi.phase2 import asda_category_map  # noqa: E402
from umwi.rules import segment  # noqa: E402


async def asda_food_count():
    f = Fetcher()
    amap = await asda_category_map(f)
    rs = await asyncio.gather(*[f.get("asda", u, "xml") for u in Asda.SITEMAPS])
    await f.close()
    seen, food = set(), 0
    for r in rs:
        for l in Asda.parse_sitemap(r.text):
            if l.product_id in seen:
                continue
            seen.add(l.product_id)
            cat = amap.get(l.extra["category_slug"], l.extra["category_slug"].replace("-", " "))
            if segment(cat, l.name)[0] == "food":
                food += 1
    return len(seen), food


def main():
    c = db.open_existing()
    # numerator: food products whose page name uses a reserved word in a meat-related sense
    # (A, B1, B2, C, D incl. fresh_meat_no_list, fish); non-meat uses (X: alcohol, eggs, goats' dairy...) excluded
    q = """SELECT p.retailer, COUNT(*) n FROM products p JOIN classification k USING(retailer, product_id)
           WHERE k.grp != 'X' GROUP BY p.retailer"""
    inscope = dict(c.execute(q).fetchall())
    abc = pd.read_sql("SELECT retailer, grp, COUNT(*) n FROM classification WHERE grp IN ('A','B1','B2','C') "
                      "GROUP BY 1,2", c).pivot(index="retailer", columns="grp", values="n").fillna(0)
    rows = []
    t_all, t_food = c.execute("SELECT COUNT(*), SUM(segment='food') FROM tesco_catalogue "
                              "WHERE fetch_status=200").fetchone()
    t_ids = json.load(open("out/sitemap_catalogue_sizes.json")).get("tesco_groceries_sitemap_ids")
    rows.append(dict(retailer="tesco", coverage="full catalogue (all pages fetched)", catalogue=t_ids,
                     catalogue_pages_ok=t_all, food_catalogue=t_food, reserved_word_food=inscope.get("tesco"),
                     share_of_food_range_pct=round(100 * inscope.get("tesco", 0) / t_food, 2) if t_food else None))
    a_all, a_food = asyncio.run(asda_food_count())
    rows.append(dict(retailer="asda", coverage="full catalogue (sitemap + shelf categories)", catalogue=a_all,
                     food_catalogue=a_food, reserved_word_food=inscope.get("asda"),
                     share_of_food_range_pct=round(100 * inscope.get("asda", 0) / a_food, 2)))
    rows.append(dict(retailer="morrisons", coverage="sitemap candidates; no food-only denominator, so no share of "
                     "range", reserved_word_food=inscope.get("morrisons"), share_of_food_range_pct=None))
    rows.append(dict(retailer="sainsburys", coverage="search results only; no share of range",
                     reserved_word_food=inscope.get("sainsburys"), share_of_food_range_pct=None))
    df = pd.DataFrame(rows)
    for g in ["A", "B1", "B2", "C"]:
        df[f"{g}_share_of_ABC_pct"] = df.retailer.map(lambda r: round(100 * abc.loc[r, g] / abc.loc[r].sum(), 1))
    df.to_csv("out/catalogue_shares.csv", index=False)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
