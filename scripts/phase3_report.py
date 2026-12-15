"""Phase 3 summary: group counts per retailer, group B breakdowns, parse success, failures, credits."""
import json
import re
import sqlite3
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 220)
OUT = Path("out")
c = db.open_existing()

p = pd.read_sql("SELECT * FROM products", c)
cl = pd.read_sql("SELECT * FROM classification", c)
d = p.merge(cl, on=["retailer", "product_id"], how="left")


def bucket(row):
    if row.segment != "food":
        return row.segment
    if row.name_verified != 1:
        return "name_not_matched"
    if pd.isna(row.grp):
        return "not_fetched"
    if row.grp == "D" and row.subtype == "fresh_meat_no_list":
        return "D_fresh_meat_no_list"
    return {"F": "fish_out_of_scope", "X": "non_meat_use"}.get(row.grp, row.grp)


d["bucket"] = d.apply(bucket, axis=1)
d.loc[d.last_fetched.isna() & d.segment.isna(), "bucket"] = "not_fetched"
order = ["A", "B1", "B2", "C", "D", "D_fresh_meat_no_list", "fish_out_of_scope", "non_meat_use", "pet_food", "nonfood",
         "name_not_matched", "not_fetched"]
t = d.pivot_table(index="retailer", columns="bucket", values="product_id", aggfunc="count", fill_value=0)
t = t.reindex(columns=[o for o in order if o in t.columns])
mk = pd.read_csv(OUT / "excluded_marketplace.csv") if (OUT / "excluded_marketplace.csv").exists() else pd.DataFrame()
if len(mk):
    t["nonfood_marketplace_tiles"] = t.index.map(mk.retailer.value_counts()).fillna(0).astype(int)
t.loc["TOTAL"] = t.sum()
head = t[["A", "B1", "B2", "C"]].copy()
head["N_headline"] = head.sum(axis=1)  # A plant-based, B1 flavour-named, B2 named for a dish or use, C contains meat
for g in ["A", "B1", "B2", "C"]:
    head[f"{g}_%"] = (100 * head[g] / head["N_headline"]).round(1)
head["D_unknown"] = t["D"]
print("== Groups per retailer\n", t.to_string(), "\n")
print("== Headline (N = A+B1+B2+C; D, fresh_meat_no_list, fish, non-meat use, pet, non-food outside)\n", head.to_string(), "\n")
# ---- sensitivity (v4 definitions): how B1 / B2 move if a definition is changed
inb = d[d.bucket.isin(["A", "B1", "B2", "C"])].copy()
inb["fl"] = inb["flags_y"].fillna("")  # classification flags (products.flags is flags_x)
fl = inb.fl
has_ft = fl.str.contains("has_flavouring_term")
vl = fl.str.contains("vegan_labelled")
trace = (inb.bucket == "C") & fl.str.contains("trace_meat")
derived = (inb.bucket == "C") & (inb.subtype == "meat_derived_only")
base = inb.bucket.value_counts()
sens = [dict(scenario="base = strict (v4 definitions)", A=base.get("A", 0), B1=base.get("B1", 0), B2=base.get("B2", 0),
             C=base.get("C", 0), moved=0)]
sens.append(dict(scenario="(a) vegan-labelled flavour products counted as A, not B",
                 A=base.get("A", 0) + vl.sum(), B1=base.get("B1", 0) - (vl & (inb.bucket == "B1")).sum(),
                 B2=base.get("B2", 0) - (vl & (inb.bucket == "B2")).sum(), C=base.get("C", 0), moved=int(vl.sum())))
for lab, mask in [("(b) trace meat (<1%) counted as B, not C", trace),
                  ("(c) meat-derived-only (fat/stock/extract/powder/skin/bones) counted as B, not C", derived)]:
    sens.append(dict(scenario=lab, A=base.get("A", 0), B1=base.get("B1", 0) + (mask & has_ft).sum(),
                     B2=base.get("B2", 0) + (mask & ~has_ft).sum(), C=base.get("C", 0) - mask.sum(),
                     moved=int(mask.sum())))
sens = pd.DataFrame(sens)
print("== Sensitivity: B1 / B2 under each definition\n", sens.to_string(index=False), "\n")
sens.to_csv(OUT / "phase3_sensitivity.csv", index=False)
t.to_csv(OUT / "phase3_groups_by_retailer.csv")
head.to_csv(OUT / "phase3_headline.csv")

# ---- group B breakdowns
B = d[d.bucket.isin(["B1", "B2"])].copy()
CATS = [("crisps", r"crisp|tortilla|chips?\b|puffs|\brings\b|popcorn|nachos|quavers|monster munch|wotsits|frazzles|skips|discos"),
        ("noodles", r"noodle|ramen|pot noodle|udon"),
        ("stock", r"\bstock\b|bouillon|gravy|\boxo\b|stock pot|stockpot"),
        ("sauces", r"sauce|marinade|seasoning|\brub\b|paste|dressing|mayo|ketchup|relish|glaze|spice mix|cooking kit"),
        ("snacks", r"snack|cracker|biscuit|\bnuts?\b|pretzel|bites|\bsticks\b|savoury|corn snack")]


def bcat(r):
    txt = f"{r.page_name} || {r.category_path}"
    for name, rx in CATS:
        if re.search(rx, str(r.page_name), re.I):
            return name
    for name, rx in CATS:
        if re.search(rx, str(r.category_path), re.I):
            return name
    return "other"


OTHER_SUB = [("seasonings & recipe mixes", r"season|spice|herb|recipe mix|\brubs?\b|marinade|gravy|stuffing|curry powder|"
                                            r"cooking ingredients|packet mix"),
             ("soups", r"\bsoups?\b"),
             ("ready meals & pies", r"ready meal|meals?\b|pies|pasties|quiche|pizza|pasta|\bdeli\b|food to go|"
                                    r"sandwich|party food|world foods|halal|kits?\b"),
             ("sweets & desserts", r"sweets|chocolate|dessert|confection|ice cream|yog|cakes?|biscuit|treats"),
             ("bakery & dairy", r"bakery|bread|cheese|dairy|milk|butter|eggs"),
             ("rice, grains & tins", r"\brice\b|grains|\btins?\b|tinned|canned|beans|pulses")]


def other_sub(r):
    for name, rx in OTHER_SUB:
        if re.search(rx, str(r.category_path), re.I) or re.search(rx, str(r.page_name), re.I):
            return name
    return "other"


B["b_category"] = B.apply(bcat, axis=1)
B.loc[B.b_category == "other", "b_category"] = "other: " + B[B.b_category == "other"].apply(other_sub, axis=1)
bc = B.pivot_table(index="b_category", columns="retailer", values="product_id", aggfunc="count", fill_value=0)
bc["total"] = bc.sum(axis=1)
print("== Group B by category\n", bc.sort_values("total", ascending=False).to_string(), "\n")
bg = B.pivot_table(index="b_category", columns="grp", values="product_id", aggfunc="count", fill_value=0)
bg["total"] = bg.sum(axis=1)
print("== Group B by category and B1/B2\n", bg.sort_values("total", ascending=False).to_string(), "\n")
bg.to_csv(OUT / "phase3_B_by_category_B1_B2.csv")
bf = B.pivot_table(index="name_has_flavour_word", columns="retailer", values="product_id", aggfunc="count", fill_value=0)
bf["total"] = bf.sum(axis=1)
print("== Group B by name_has_flavour_word (1 = name says flavour/flavoured)\n", bf.to_string(), "\n")
bs = B.groupby(["grp", "subtype"]).size()
print("== Group B subtype\n", bs.to_string(), "\n")
bc.to_csv(OUT / "phase3_B_by_category.csv")
bf.to_csv(OUT / "phase3_B_by_flavour_word.csv")
B[["retailer", "product_id", "page_name", "brand", "b_category", "grp", "subtype", "name_has_flavour_word",
   "matched_terms", "ingredients_text", "url"]].to_csv(OUT / "group_B_products.csv", index=False)

# ---- D review list (names only, no sampling): label each as fresh_meat / food_to_go / other
Dr = d[d.bucket == "D"][["retailer", "product_id", "url", "page_name", "category_path", "reason"]].copy()
Dr["my_label"] = ""
Dr.rename(columns={"page_name": "name"}).sort_values(["retailer", "name"]).to_csv(OUT / "D_review.csv", index=False)
print(f"== D_review.csv: {len(Dr)} rows ({Dr.retailer.value_counts().to_dict()})\n")

# ---- parse success & failures
f = d[d.last_fetched.notna()]
ps = f.groupby("retailer").agg(fetched=("product_id", "size"),
                               ingredients_ok=("ingredients_status", lambda s: (s == "ok").sum()),
                               missing=("ingredients_status", lambda s: (s == "missing").sum()),
                               parse_error=("ingredients_status", lambda s: (s == "parse_error").sum()))
food = f[(f.segment == "food") & (f.name_verified == 1)]
ps["food_ing_ok_%"] = (100 * food.groupby("retailer").ingredients_status.apply(lambda s: (s == "ok").mean())).round(1)
ps["page_parse_ok_%"] = (100 * (1 - ps.parse_error / ps.fetched)).round(1)
print("== Parse success (product pages)\n", ps.to_string(), "\n")
fl = pd.read_sql("""SELECT retailer, COUNT(*) requests, SUM(credits) credits,
                    SUM(status IN (0,299,403,429) OR status>=500) failures, SUM(status=404) http_404
                    FROM fetch_log GROUP BY retailer""", c)
fl["failure_%"] = (100 * fl.failures / fl.requests).round(2)
fl.loc[len(fl)] = ["TOTAL", fl.requests.sum(), fl.credits.sum(), fl.failures.sum(), fl.http_404.sum(),
                   round(100 * fl.failures.sum() / fl.requests.sum(), 2)]
print("== Requests, credits, failures (all phases)\n", fl.to_string(index=False))
ps.to_csv(OUT / "phase3_parse_success.csv")
fl.to_csv(OUT / "phase3_credits_failures.csv", index=False)
