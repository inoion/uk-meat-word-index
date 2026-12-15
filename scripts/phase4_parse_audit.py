"""v4 ingredient-parse audit (no fetching): re-parse every in-scope product page from data/raw and flag rows whose
ingredients_text likely came from the wrong page block.

Checks per row:
  reparse_diff     the current adapter gives a different ingredients text than the stored one
  multi_block      the page carries more than one ingredients block for the product
  meat_mismatch    fresh meat/poultry/game category, the name names a meat, but the ingredient text names no meat
                   (e.g. Morrisons pork shoulder carrying a cheese's ingredients)
Fix applied: stored ingredients_text is replaced by the re-parse when they differ; rows with meat_mismatch get the
product flag 'ingredients_mismatch' (the classifier then treats the list as unusable -> D fresh_meat_no_list).
Writes out/ingredient_parse_audit.csv and prints rows changed per retailer.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

import pandas as pd
from selectolax.lexbor import LexborHTMLParser as HTMLParser

sys.path.insert(0, "src")
from umwi import db  # noqa: E402
from umwi.adapters.retailers import ADAPTERS  # noqa: E402
from umwi.classify import ACCOMPANIMENT, B_TYPE_NAME, meat_hits, plant_signal, real_ingredients  # noqa: E402
from umwi.fetch import RAW, sha1  # noqa: E402
from umwi.phase2 import split_may_contain  # noqa: E402
from umwi.rules import fresh_meat_cat  # noqa: E402

NAME_MEAT = re.compile(r"\b(pork|beef|chicken|turkey|lamb|mutton|duck|goose|venison|rabbit|pheasant|partridge|"
                       r"guinea fowl|poussin|quail|gammon|bacon|ham|veal|goat|steaks?|sirloin|rump|brisket|mince|"
                       r"sausages?|chops?|joint|loin|shoulder|belly|ribs?|wings?|thighs?|drumsticks?|breasts?)\b", re.I)


def block_count(retailer: str, text: str) -> int:
    t = HTMLParser(text)
    if retailer == "tesco":
        p = t.css_first("#accordion-panel-ingredients-panel")
        return sum(1 for h in (p.css("h3") if p else []) if re.match(r"^\s*ingredients\s*$", h.text(), re.I))
    if retailer == "sainsburys":
        return len(t.css('[data-testid="accordion-item-ingredients"]'))
    if retailer == "morrisons":
        return sum(1 for h in t.css("h2") if re.match(r"^\s*ingredients", h.text(), re.I))
    if retailer == "asda":
        return sum(1 for h in t.css("p.chakra-text") if re.match(r"^\s*ingredients\s*$", h.text(), re.I))
    return 0


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def main():
    conn = db.connect()
    rows = conn.execute("SELECT retailer, product_id, url, page_name, category_path, ingredients_text, "
                        "ingredients_status, flags, brand, labels FROM products WHERE segment='food' AND name_verified=1 "
                        "AND last_fetched IS NOT NULL").fetchall()
    out = []
    for i, r in enumerate(rows):
        path = RAW / r["retailer"] / f"{sha1(r['url'])}.html.gz"
        rec = dict(retailer=r["retailer"], product_id=r["product_id"], url=r["url"], name=r["page_name"],
                   category_path=r["category_path"], old_ingredients=(r["ingredients_text"] or "")[:300])
        if not path.exists():
            rec["issue"] = "raw_missing"
            out.append(rec)
            continue
        text = gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
        prod = ADAPTERS[r["retailer"]].parse_product(text, r["url"])
        new_ing, _ = split_may_contain(prod.ingredients_text)
        issues = []
        nb = block_count(r["retailer"], text)
        if nb > 1:
            issues.append(f"multi_block({nb})")
        if norm(new_ing) != norm(r["ingredients_text"]):
            issues.append("reparse_diff")
            conn.execute("UPDATE products SET ingredients_text=?, ingredients_status=? WHERE retailer=? AND "
                         "product_id=?", (new_ing, prod.ingredients_status, r["retailer"], r["product_id"]))
        ing = new_ing or ""
        flags = json.loads(r["flags"] or "[]")
        name = r["page_name"] or ""
        veg = re.search(r"vegan|vegetarian", " ".join(json.loads(r["labels"] or "[]")), re.I)
        # plant-based products, flavour products, accompaniments and boilerplate-only text are not mismatches
        mism = bool(real_ingredients(ing) and fresh_meat_cat(r["category_path"] or "") and NAME_MEAT.search(name)
                    and not meat_hits(ing) and not veg and not plant_signal(name, r["brand"], "", "")
                    and not B_TYPE_NAME.search(name) and not ACCOMPANIMENT.search(name))
        if mism:
            issues.append("meat_mismatch")
            if "ingredients_mismatch" not in flags:
                flags.append("ingredients_mismatch")
        elif "ingredients_mismatch" in flags:
            flags.remove("ingredients_mismatch")
        conn.execute("UPDATE products SET flags=? WHERE retailer=? AND product_id=?",
                     (json.dumps(flags), r["retailer"], r["product_id"]))
        if issues:
            rec.update(issue=";".join(issues), new_ingredients=ing[:300])
            out.append(rec)
        if i % 2000 == 0:
            print(f"  {i}/{len(rows)}", flush=True)
    conn.commit()
    df = pd.DataFrame(out)
    df.to_csv("out/ingredient_parse_audit.csv", index=False)
    if df.empty:
        print("no issues")
        return
    for k in ("multi_block", "reparse_diff", "meat_mismatch", "raw_missing"):
        df[k] = df.issue.str.contains(k)
    print(df.groupby("retailer")[["multi_block", "reparse_diff", "meat_mismatch", "raw_missing"]].sum())


if __name__ == "__main__":
    main()
