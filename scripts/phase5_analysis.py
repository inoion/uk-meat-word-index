"""Phase 5: analysis tables (out/phase5/*.csv), charts (out/charts/*.png), the public dataset and its data dictionary.

Reads the frozen v4 classification (data/study.db, copy in data/study_v4.db). No fetching.
Headline N = A + B1 + B2 + C. Strict definition (primary): any meat-derived ingredient (fat, stock, extract, powder,
skin, bones) counts as meat. Loose (scenario c): those 'meat_derived_only' C products move to B.
"""
import json
import sqlite3
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

OUT, T, CH = Path("out"), Path("out/phase5"), Path("out/charts")
T.mkdir(parents=True, exist_ok=True)
CH.mkdir(parents=True, exist_ok=True)
RET = {"tesco": "Tesco", "asda": "Asda", "morrisons": "Morrisons", "sainsburys": "Sainsbury's"}
# colours: reference categorical slots 1-3 (validated adjacent order); neutral grays for context marks
COL = {"A": "#257de0", "B1": "#f47230", "B2": "#00b894"}
INK, INK2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#8c8c8c"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titlesize": 12, "axes.titleweight": "bold",
                     "axes.titlelocation": "left", "figure.dpi": 100})

c = db.open_existing()
p = pd.read_sql("SELECT * FROM products WHERE last_fetched IS NOT NULL", c)
k = pd.read_sql("SELECT retailer, product_id, grp, subtype, reason, flags AS class_flags, method_version "
                "FROM classification", c)
d = p.merge(k, on=["retailer", "product_id"], how="left")


def bucket(r):
    if r.segment in ("pet_food", "nonfood", "name_not_matched"):
        return r.segment
    if r.grp == "D" and r.subtype == "fresh_meat_no_list":
        return "D_fresh_meat_no_list"
    return {"F": "fish_out_of_scope", "X": "non_meat_use"}.get(r.grp, r.grp)


d["group"] = d.apply(bucket, axis=1)
d["retailer_name"] = d.retailer.map(RET)
d["terms"] = d.matched_terms.fillna("[]").map(json.loads)
HEAD = ["A", "B1", "B2", "C"]
h = d[d.group.isin(HEAD)].copy()
h["derived_only"] = (h.group == "C") & (h.subtype == "meat_derived_only")
h["has_ft"] = h.class_flags.fillna("").str.contains("has_flavouring_term")
B = h[h.group.isin(["B1", "B2"])].copy()
mk = pd.read_csv(OUT / "excluded_marketplace.csv")


def save(df, name, index=True):
    df.to_csv(T / f"{name}.csv", index=index)
    return df


def barh_end_labels(ax, bars, fmt="{:,.0f}", pad=3):
    for b in bars:
        w = b.get_width()
        ax.annotate(fmt.format(w), (b.get_x() + w, b.get_y() + b.get_height() / 2), xytext=(pad, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK)


def style(ax, xgrid=True):
    ax.grid(axis="x" if xgrid else "y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def note(fig, text):
    fig.text(0.01, 0.01, text, fontsize=8, color=INK2, ha="left", va="bottom")


# ---------------------------------------------------------------- 1. group counts
order = ["A", "B1", "B2", "C", "D", "D_fresh_meat_no_list", "fish_out_of_scope", "non_meat_use", "pet_food",
         "nonfood", "name_not_matched"]
g = d.pivot_table(index="retailer_name", columns="group", values="product_id", aggfunc="count", fill_value=0)
g = g.reindex(columns=order, fill_value=0)
g["tesco_marketplace_tiles_excluded"] = g.index.map(mk.retailer.map(RET).value_counts()).fillna(0).astype(int)
g.loc["Total"] = g.sum()
g["N_headline"] = g[HEAD].sum(axis=1)
for x in HEAD:
    g[f"{x}_pct"] = (100 * g[x] / g.N_headline).round(1)
save(g, "groups_by_retailer")
save(g.loc[["Total"]].T.rename(columns={"Total": "count"}), "groups_overall")

# compact view asked for: A, B1, B2, C, D, fish, excluded
comp = pd.DataFrame({"A": g.A, "B1": g.B1, "B2": g.B2, "C": g.C, "D (no usable list)": g.D + g.D_fresh_meat_no_list,
                     "fish (out of scope)": g.fish_out_of_scope,
                     "excluded (non-meat use, pet, non-food, name not matched)":
                         g.non_meat_use + g.pet_food + g.nonfood + g.name_not_matched})
save(comp, "groups_compact")

# chart 1: share of headline that is A / B1 / B2 (C = the rest)
rows = ["Tesco", "Asda", "Morrisons", "Sainsbury's", "Total"]
fig, ax = plt.subplots(figsize=(8.5, 3.6))
left = pd.Series(0.0, index=rows)
for x, lab in [("A", "A plant-based substitute"), ("B1", "B1 flavour-named"), ("B2", "B2 named for a dish or use")]:
    v = 100 * g.loc[rows, x] / g.loc[rows, "N_headline"]
    ax.barh(rows, v, left=left, color=COL[x], height=0.55, label=lab, edgecolor="white", linewidth=2)
    left += v
for i, r in enumerate(rows):
    bshare = 100 * (g.loc[r, "B1"] + g.loc[r, "B2"]) / g.loc[r, "N_headline"]
    ax.annotate(f"B {bshare:.1f}%  ·  A {100 * g.loc[r, 'A'] / g.loc[r, 'N_headline']:.1f}%", (left[r], i), xytext=(4, 0),
                textcoords="offset points", va="center", fontsize=9, color=INK)
ax.invert_yaxis()
ax.set_xlim(0, 20)
ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(5))
ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0f}%")
style(ax)
ax.set_title("Meat-word product listings: plant-based (A) and no meat ingredient (B1, B2)")
ax.legend(frameon=False, ncol=3, loc="lower right", bbox_to_anchor=(1, -0.32), fontsize=9)
note(fig, f"Share of A+B1+B2+C (N = {int(g.loc["Total", "N_headline"]):,} listings); the rest is C (contains meat). "
          "Strict definition: meat fat, stock, extract or powder counts as meat. Classifier v4.")
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(CH / "01_headline_share_by_retailer.png", dpi=200)
plt.close(fig)

# chart 2: everything outside the headline, totals
ex = pd.Series({"D: no usable ingredient list": g.loc["Total", "D"],
                "D: fresh meat, no list": g.loc["Total", "D_fresh_meat_no_list"],
                "Fish / seafood": g.loc["Total", "fish_out_of_scope"],
                "Non-meat use (alcohol, goat dairy, brands...)": g.loc["Total", "non_meat_use"],
                "Pet food": g.loc["Total", "pet_food"], "Non-food": g.loc["Total", "nonfood"],
                "Tesco Marketplace tiles": g.loc["Total", "tesco_marketplace_tiles_excluded"]}).sort_values()
fig, ax = plt.subplots(figsize=(8.5, 3.6))
barh_end_labels(ax, ax.barh(ex.index, ex.values, color=NEUTRAL, height=0.55))
style(ax)
ax.set_title("Listings outside the headline count")
ax.set_xlim(0, ex.max() * 1.15)
note(fig, "All four retailers. These are not in A/B1/B2/C and not in any headline percentage.")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(CH / "02_outside_headline.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 2. B by category and by term
gb = pd.read_csv(OUT / "group_B_products.csv", dtype={"product_id": str})[["retailer", "product_id", "b_category"]]
B["product_id"] = B.product_id.astype(str)
B = B.merge(gb, on=["retailer", "product_id"], how="left")
B["b_category"] = B.b_category.fillna("other: other")
B["b_cat_short"] = B.b_category.where(~B.b_category.str.startswith("other"), "other")
bc = B.pivot_table(index="b_category", columns="group", values="product_id", aggfunc="count", fill_value=0)
bc["total"] = bc.sum(axis=1)
bc = save(bc.sort_values("total", ascending=False), "B_by_category")
cs = B.pivot_table(index="b_cat_short", columns="group", values="product_id", aggfunc="count", fill_value=0)
cs = cs.loc[cs.sum(axis=1).sort_values().index]


def stacked_b(ax, df):
    left = pd.Series(0, index=df.index)
    for x, lab in [("B1", "B1 flavour-named"), ("B2", "B2 named for a dish or use")]:
        ax.barh(df.index, df[x], left=left, color=COL[x], height=0.6, label=lab, edgecolor="white", linewidth=2)
        left = left + df[x]
    for i, v in enumerate(left):
        ax.annotate(f"{v:,}", (v, i), xytext=(3, 0), textcoords="offset points", va="center", fontsize=9)
    ax.set_xlim(0, left.max() * 1.12)
    style(ax)
    ax.legend(frameon=False, loc="lower right")


fig, ax = plt.subplots(figsize=(8.5, 3.8))
stacked_b(ax, cs)
ax.set_title("Group B (no meat ingredient) by product type")
note(fig, f"B1 + B2 = {len(B):,} listings, four retailers. 'other' = seasonings, recipe mixes, ready meals, soups.")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(CH / "03_B_by_category.png", dpi=200)
plt.close(fig)

bt = B.explode("terms").pivot_table(index="terms", columns="group", values="product_id", aggfunc="count",
                                    fill_value=0)
bt["total"] = bt.sum(axis=1)
bt = save(bt.sort_values("total", ascending=False), "B_by_term")
fig, ax = plt.subplots(figsize=(8.5, 3.8))
stacked_b(ax, bt[["B1", "B2"]].head(10).iloc[::-1])
ax.set_title("Group B by the meat word in the name (top 10)")
note(fig, "A name can carry more than one word, so terms sum to more than the product count.")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(CH / "04_B_by_term.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 3. branded vs own-label
h["label_type"] = h.is_own_label.map({1: "own-label", 0: "branded"}).fillna("branded")
ol = h.pivot_table(index="group", columns="label_type", values="product_id", aggfunc="count", fill_value=0)
ol.loc["B1+B2"] = ol.loc["B1"] + ol.loc["B2"]
ol["own_label_pct"] = (100 * ol["own-label"] / (ol["own-label"] + ol["branded"])).round(1)
save(ol, "own_label_vs_branded")
olr = h[h.group.isin(["B1", "B2"])].pivot_table(index="retailer_name", columns="label_type", values="product_id",
                                                  aggfunc="count", fill_value=0)
olr["own_label_pct"] = (100 * olr["own-label"] / olr.sum(axis=1)).round(1)
save(olr, "own_label_B_by_retailer")
fig, ax = plt.subplots(figsize=(8.5, 3.0))
v = ol.loc[["A", "B1", "B2", "C"], "own_label_pct"].iloc[::-1]
bars = ax.barh(v.index, v.values, color=[COL.get(x, NEUTRAL) for x in v.index], height=0.55)
barh_end_labels(ax, bars, "{:.0f}%")
ax.set_xlim(0, 100)
ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0f}%")
style(ax)
ax.set_title("Own-label share of each group")
note(fig, "Own-label = the retailer's own brand (Tesco, ASDA, Morrisons, Sainsbury's and their sub-brands).")
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(CH / "05_own_label_share.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 4. top brands in B1/B2
_b = B.brand.fillna("(no brand)").str.strip().str.replace("’", "'")
_key = _b.str.casefold().str.replace(r"^(tesco|asda|morrisons|sainsbury's)\b.*", r"\1", regex=True)
_disp = {"tesco": "Tesco (own label)", "asda": "ASDA (own label)", "morrisons": "Morrisons (own label)",
         "sainsbury's": "Sainsbury's (own label)"}
_disp.update({k_: v_ for k_, v_ in _b.groupby(_key).agg(lambda s_: s_.mode().iat[0]).items() if k_ not in _disp})
B["brand_n"] = _key.map(_disp)  # case variants (POT NOODLE / Pot Noodle) merged
tb = B.groupby("brand_n").agg(products=("product_id", "size"), B1=("group", lambda s: (s == "B1").sum()),
                              B2=("group", lambda s: (s == "B2").sum()),
                              top_term=("terms", lambda s: pd.Series([t for x in s for t in x]).mode().iat[0]),
                              example=("page_name", "first")).sort_values("products", ascending=False).head(20)
save(tb, "top20_brands_B")
fig, ax = plt.subplots(figsize=(8.5, 6))
stacked_b(ax, tb[["B1", "B2"]].iloc[::-1])
ax.set_title("Top 20 brands in group B")
note(fig, "Counts are product listings across four retailers; the same product sold at two retailers counts twice.")
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(CH / "06_top20_brands_B.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 5. name_has_flavour_word
fw = h.pivot_table(index="group", columns="name_has_flavour_word", values="product_id", aggfunc="count",
                   fill_value=0).rename(columns={0: "name_without_flavour_word", 1: "name_says_flavour"})
fw["flavour_word_pct"] = (100 * fw.name_says_flavour / fw.sum(axis=1)).round(1)
save(fw, "name_has_flavour_word")
fig, ax = plt.subplots(figsize=(8.5, 3.0))
v = fw.loc[["A", "B1", "B2", "C"], "flavour_word_pct"].iloc[::-1]
bars = ax.barh(v.index, v.values, color=[COL.get(x, NEUTRAL) for x in v.index], height=0.55)
barh_end_labels(ax, bars, "{:.0f}%")
ax.set_xlim(0, 100)
ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0f}%")
style(ax)
ax.set_title("Share of each group whose name says 'flavour' or 'flavoured'")
note(fig, f"Group B: {int(fw.loc[['B1','B2'],'name_says_flavour'].sum())} of {len(B)} names say flavour; "
          "the rest use the meat word with no qualifier.")
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(CH / "07_flavour_word_in_name.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 6. strict vs loose range
rng = []
for r in rows:
    s = h if r == "Total" else h[h.retailer_name == r]
    n = len(s)
    b_strict = s.group.isin(["B1", "B2"]).sum()
    a = (s.group == "A").sum()
    moved = s.derived_only.sum()
    rng.append(dict(retailer=r, N_headline=n, A=a, B_strict=b_strict, B_loose=b_strict + moved,
                    no_meat_derived_pct_strict=round(100 * (a + b_strict) / n, 1),
                    no_meat_tissue_pct_loose=round(100 * (a + b_strict + moved) / n, 1),
                    B_pct_strict=round(100 * b_strict / n, 1), B_pct_loose=round(100 * (b_strict + moved) / n, 1),
                    moved_meat_derived_only=moved))
rng = save(pd.DataFrame(rng), "strict_vs_loose", index=False)
fig, ax = plt.subplots(figsize=(8.5, 3.6))
y = range(len(rows))
ax.hlines(y, rng.B_pct_strict, rng.B_pct_loose, color=NEUTRAL, linewidth=2)
ax.scatter(rng.B_pct_strict, y, s=70, color=COL["A"], zorder=3, edgecolor="white", linewidth=2,
           label="Strict: no meat-derived ingredient")
ax.scatter(rng.B_pct_loose, y, s=70, color=COL["B1"], zorder=3, edgecolor="white", linewidth=2,
           label="Loose: no meat tissue (may contain fat, extract or powder)")
for i, r in rng.iterrows():
    ax.annotate(f"{r.B_pct_strict:.1f}%", (r.B_pct_strict, i), xytext=(-6, 0),
                textcoords="offset points", ha="right", va="center", fontsize=9)
    ax.annotate(f"{r.B_pct_loose:.1f}%", (r.B_pct_loose, i), xytext=(6, 0),
                textcoords="offset points", ha="left", va="center", fontsize=9)
ax.set_yticks(list(y), rows)
ax.invert_yaxis()
ax.set_xlim(0, 20)
ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(5))
ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0f}%")
style(ax)
ax.set_title("Group B (not plant-based, no meat ingredient): strict and loose definitions")
ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, -0.36), ncol=2, fontsize=9)
note(fig, "B1+B2 as a share of A+B1+B2+C; A (plant-based, 2.5% overall) is the same under both.\nLoose moves 348 listings whose only meat is fat, stock, extract, powder, skin "
          "or bones from C to B.")
fig.tight_layout(rect=(0, 0.09, 1, 1))
fig.savefig(CH / "08_strict_vs_loose_range.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- 7. terms in A vs B
hx = h.assign(grpAB=h.group.map({"A": "A", "B1": "B", "B2": "B"})).dropna(subset=["grpAB"]).explode("terms")
tab = hx.pivot_table(index="terms", columns="grpAB", values="product_id", aggfunc="nunique", fill_value=0)
nA, nB = (h.group == "A").sum(), h.group.isin(["B1", "B2"]).sum()
tab["A_pct_of_A"] = (100 * tab.A / nA).round(1)
tab["B_pct_of_B"] = (100 * tab.B / nB).round(1)
tab = save(tab.sort_values("B", ascending=False), "terms_A_vs_B")
top = tab.assign(m=tab[["A_pct_of_A", "B_pct_of_B"]].max(axis=1)).sort_values("m", ascending=False).head(8)
top = top.iloc[::-1]
fig, ax = plt.subplots(figsize=(8.5, 4.2))
yy = range(len(top))
ba = ax.barh([i + 0.2 for i in yy], top.A_pct_of_A, height=0.36, color=COL["A"], label=f"A plant-based (n={nA})")
bb = ax.barh([i - 0.2 for i in yy], top.B_pct_of_B, height=0.36, color=COL["B1"], label=f"B1+B2 (n={nB})")
barh_end_labels(ax, ba, "{:.0f}%")
barh_end_labels(ax, bb, "{:.0f}%")
ax.set_yticks(list(yy), top.index)
ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0f}%")
ax.set_xlim(0, top[["A_pct_of_A", "B_pct_of_B"]].max().max() * 1.15)
style(ax)
ax.set_title("Which meat words plant-based and flavour listings use")
ax.legend(frameon=False, loc="lower right")
note(fig, "Share of listings in each group whose name carries the word.")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(CH / "09_terms_A_vs_B.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- dataset + dictionary
ds = d.assign(
    name=d.page_name.fillna(d.listing_name), group=d.group.fillna(d.segment),
    in_headline=d.group.isin(HEAD).astype(int),
    meat_derived_only=((d.group == "C") & (d.subtype == "meat_derived_only")).astype(int),
    trace_meat=d.class_flags.fillna("").str.contains("trace_meat").astype(int),
    vegan_labelled=d.class_flags.fillna("").str.contains("vegan_labelled").astype(int),
    no_ingredient_list_A=d.class_flags.fillna("").str.contains("no_ingredient_list").astype(int),
    fetched_date=d.last_fetched.str[:10], method_version=d.method_version.fillna("v4"),
    flags=d.class_flags.fillna(d.flags))
cols = ["retailer", "product_id", "url", "name", "brand", "is_own_label", "category_path", "matched_terms",
        "name_has_flavour_word", "group", "in_headline", "subtype", "reason", "meat_derived_only", "trace_meat",
        "vegan_labelled", "no_ingredient_list_A", "flags", "labels", "ingredients_status", "ingredients_text", "price",
        "fetched_date", "method_version"]
(OUT / "private").mkdir(exist_ok=True)
(OUT / "public").mkdir(exist_ok=True)
full = ds[cols].sort_values(["retailer", "group", "name"])
full.to_csv(OUT / "private" / "uk_meat_word_index_dataset_full.csv", index=False)  # git-ignored
full.drop(columns=["ingredients_text", "price"]).to_csv(OUT / "public" / "uk_meat_word_index_dataset_public.csv",
                                                       index=False)
DICT = """# Data dictionary: out/public/uk_meat_word_index_dataset_public.csv

One row per product listing (the same product sold at several retailers appears once per retailer) fetched whose listing or slug matched one of the 31 reserved meat words
(four retailers; Tesco Marketplace tiles are excluded and counted separately, not listed in the public files).
Classifier version v4 (frozen 2026-12-14). Public product pages only; no personal data.
License: CC BY 4.0, attribution "ScrapeOps" (see LICENSE-DATA.md).
The public file omits ingredients_text and price; the full file (out/private/) is kept out of the repository.

| Column | Meaning |
|---|---|
| retailer | tesco, asda, morrisons, sainsburys |
| product_id | Retailer's product ID |
| url | Public product page |
| name | Product name as shown on the page |
| brand | Brand from the page (Sainsbury's: page attribute, not JSON-LD) |
| is_own_label | 1 = retailer's own brand or sub-brand |
| category_path | Breadcrumb / shelf path (Asda: shelf from the sitemap URL mapped through Asda's category sitemap) |
| matched_terms | Reserved meat words found in the name (JSON list; whole-word, with plurals) |
| name_has_flavour_word | 1 = name says "flavour" or "flavoured" |
| group | A plant-based substitute; B1 no meat ingredient, lists a flavouring term; B2 no meat ingredient, no flavouring term (named for a dish or use); C contains a meat ingredient; D no usable ingredient list; D_fresh_meat_no_list fresh meat/poultry/game with no list; fish_out_of_scope; non_meat_use (alcohol, goat dairy, eggs, beef tomato, lamb's lettuce, brand names, steak-cut potatoes); pet_food; nonfood; name_not_matched (page name has no reserved word) |
| in_headline | 1 = group is A, B1, B2 or C (the headline base N) |
| subtype | C: meat_derived_only or meat_category; D: fresh_meat_no_list; B1/B2: flavouring / no_flavouring_term |
| reason | Rule that decided the group (e.g. "meat ingredient: chicken", "name: vegan") |
| meat_derived_only | 1 = C, and every meat ingredient is fat, stock, extract, powder, skin or bones (moves to B under the loose definition) |
| trace_meat | 1 = C, and every meat ingredient with a stated % is under 1% |
| vegan_labelled | 1 = carries a plant-based claim but is a flavour product (stock, crisps, noodles...), so B not A |
| no_ingredient_list_A | 1 = in A on an explicit name/brand claim but the page has no ingredient list |
| flags | All rule flags for the listing (JSON list), e.g. has_flavouring_term, veg_label, trace_meat, ingredients_mismatch |
| labels | Diet labels found on the page (vegan, vegetarian, halal...) |
| ingredients_status | ok / missing / parse_error |
| ingredients_text | Full file only (not public): ingredient list as published, may-contain text removed |
| price | Full file only (not public): price on the fetch date (GBP) |
| fetched_date | Date the page was fetched |
| method_version | Classifier version |
"""
(OUT / "data_dictionary.md").write_text(DICT, encoding="utf-8")
print(comp.to_string(), "\n")
print(rng.to_string(index=False), "\n")
print(bc.to_string(), "\n")
print(bt.head(12).to_string(), "\n")
print(ol.to_string(), "\n", olr.to_string(), "\n")
print(tb.to_string(), "\n")
print(fw.to_string(), "\n")
print(tab.head(15).to_string())
print("dataset rows:", len(ds))
