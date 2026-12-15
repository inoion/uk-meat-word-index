"""Phase 3: assign each in-scope product to exactly one group with a reason.

v4 (frozen): plural "flavours" is a flavouring term; A needs an explicit plant-based claim in name/brand (or a label
claim on a product named as a meat analogue), never the shelf category alone; crisps/snacks/noodles/stock/seasonings
are never A; A without an ingredient list is kept on an explicit claim and flagged no_ingredient_list; ingredient
text that belongs to another product (parse audit flag ingredients_mismatch) is treated as no list.

Groups (v2): A, B1 (no meat ingredient, lists a flavouring term), B2 (no meat ingredient, no flavouring term),
C, D (no usable list; subtype fresh_meat_no_list from category), F = fish_out_of_scope (fish/seafood products:
UK/EU meat-name guidance does not cover them), X = out_of_scope (reserved word used in a non-meat sense:
alcohol, eggs, beef tomato, goats' dairy, lamb's lettuce, brand names). F and X are outside the headline.

In scope: segment == 'food' and name verified on the fetched page.
Out of scope (reported separately, never in A-D): nonfood, pet_food, name_not_matched.
Order of rules: A (plant-based signal) -> C (meat ingredient) -> B (ingredients, no meat) -> D (no usable list).
"""
from __future__ import annotations

import json
import re
import sqlite3

import pandas as pd

from . import db
from .rules import fresh_meat_cat
from .terms import CUTS, OTHER, match_terms

METHOD_VERSION = "v4"

# ---------------------------------------------------------------- A: plant-based substitute
PLANT_NAME = re.compile(
    r"\bvegan\b|\bvegetarian\b|\bveggie\b|meat[- ]?free|plant[- ]?based|\bmeatless\b|meat alternative|"
    r"\bno[- ](chicken|beef|pork|bacon|meat|duck|lamb|turkey|steak)\b|\bnot (chicken|bacon|beef|pork)\b|"
    r"\bisn'?t (bacon|chicken|pork|beef|lamb|steak)\b|\bchick'?n\b|\bfacon\b|"
    r"\b(chicken|beef|bacon|pork|lamb|duck|turkey|steak)[- ]style\b|\bmycoprotein\b|\bseitan\b|\btofu\b|"
    r"\bjackfruit\b|soya (mince|chunks|pieces)|\bfree from meat\b|made from plants?\b", re.I)
PLANT_BRANDS = [
    "this", "this isn't", "la vie", "vivera", "quorn", "richmond meat free", "squeaky bean", "linda mccartney",
    "beyond meat", "heura", "naturli", "oumph", "moving mountains", "vfc", "plant chef", "wicked kitchen",
    "plant pioneers", "plant based by asda", "omv", "omv!", "v taste", "morrisons plant revolution", "gardein",
    "tofurky", "meatless farm", "fry's", "cauldron", "the vegetarian butcher", "vegetarian butcher", "lightlife",
    "shicken", "tofoo", "taifun", "garden gourmet", "vegideli", "naked glory", "redefine meat", "novameat",
    "planted", "symplicity", "mheat", "clive's", "dee's", "allplants", "deliciously ella",
    "impossible", "like",  # v4: meat-free brands previously caught only by the shelf category
]
_BRAND_RX = re.compile(r"^(" + "|".join(re.escape(b) for b in sorted(PLANT_BRANDS, key=len, reverse=True)) + r")\b",
                       re.I)

# ---------------------------------------------------------------- C: meat ingredients (word list)
MEAT_WORDS = [
    # animals / meats
    "pork", "beef", "veal", "chicken", "turkey", "lamb", "mutton", "goat", "duck", "goose", "venison", "rabbit",
    "pheasant", "partridge", "guinea fowl", "poussin", "quail", "boar", "ox", "oxtail", "poultry", "game",
    # products
    "bacon", "ham", "gammon", "pancetta", "prosciutto", "chorizo", "salami", "pepperoni", "lardons?",
    "black pudding", "haggis", "nduja", "mortadella", "bresaola", "biltong",
    "meat", "meats",  # v3: dish words (sausages, meatballs, hot dogs) removed; the meat inside is named
    # fats, extracts, offal
    "lard", "suet", "tallow", "dripping", "chicken fat", "beef fat", "pork fat", "duck fat", "goose fat",
    "meat extract", "beef extract", "chicken extract", "chicken powder", "beef powder", "pork rind", "crackling",
    "chicken skin", "bone broth", "bones?", "liver", "kidney", "offal", "tripe",
    "beef stock", "chicken stock", "pork stock", "lamb stock", "ham stock",
    # v3 (Phase 4 adjudication): cuts and game named on their own in ingredient lists
    "steaks?", "sirloin", "round steak", "diced steak", "fillets?", "rib ?eye", "rump", "brisket", "wagyu",
    "ostrich", "antelope", "bison", "kangaroo", "wild boar", "springbok", "crocodile", "elk", "reindeer",
]
_MEAT_RX = re.compile(r"(?<![a-z])(" + "|".join(sorted(MEAT_WORDS, key=len, reverse=True)) + r")(?![a-z])", re.I)

# Phrases that contain a meat word but are not meat (removed before matching)
NOT_MEAT_PHRASES = re.compile(
    r"\b(chicken|beef|bacon|pork|lamb|ham|turkey|duck|meat|steak|sausage)s?[- ]?(flavou?r(ing|ings|ed|s)?|style|"
    r"alternative|substitute|free|seasoning flavour)\b|"
    r"\b(vegan|vegetarian|veggie|plant[- ]based|meat[- ]free|mock|faux|no|without|free from|quorn( meat[- ]free)?|mycoprotein|plant)\s+"
    r"(chicken|beef|bacon|pork|lamb|ham|meat|sausages?|mince|suet|steaks?|fillets?|pieces|chunks)( (lardons|pieces|strips|chunks|rashers|mince))?\b|"
    r"\b(chicken|beef|bacon|pork|lamb|turkey|duck|steak)s? (seasoning|sauce|marinade|rub|spice|cut|crisps|snacks?|"
    r"noodles?)\b|"
    r"\b(chicken|beef|bacon|pork|lamb|turkey|duck|steak|ham)\s*(&|and)\s*[a-z]+( [a-z]+)? flavou?r\w*|"
    r"\b(fish|cod|haddock|salmon|tuna|pollock|hake|plaice|mackerel|trout|sea ?bass|basa|coley|anchov(y|ies)|"
    r"sardines?|swordfish|monkfish|halibut|seabream|kipper|herring)\s+(loins?|fillets?|steaks?)\b|"
    r"\bfillets? of (fish|cod|haddock|salmon|tuna|pollock|hake|plaice|mackerel|trout|anchov(y|ies)|herring)\b|"
    r"\b(vegetable|veg|plant|palm|vegan) (suet|dripping|stock|bouillon|mince|fat)\b|"
    r"\b(duck|hen|chicken|goose|quail)'?s? eggs?\b|\blamb'?s lettuce\b|\bheart of palm\b|\bsweetheart\b|"
    r"\bsmoke(d)? flavou?r\b|\bmeat[- ]like\b|\bcoconut meat\b|\bkidney beans?\b|\bcod liver\b|"
    r"\b(from|of|in|produce of|origin:?|grown in|made in)\s+turkey\b|\bgoat'?s?'? (whole |skimmed |semi[- ]skimmed )?(cheese|milk|butter|yo[g]?hurt|cream|whey|curd|lactose|kefir|"
    r"protein)\b|"
    r"\bbeef ?(steak )?tomato(es)?\b|\bartichoke hearts?\b", re.I)
ANIMAL_NOT_MEAT = re.compile(r"\b(pork |beef |bovine |porcine |fish )?(gelatine?|collagen|rennet|isinglass)\b|"
                             r"\bshellac\b|\bcarmine\b|\bcochineal\b", re.I)
FISH = re.compile(r"\b(fish|anchov(y|ies)|tuna|salmon|cod|pollock|prawns?|shrimps?|crab|mackerel|sardines?|"
                  r"fish sauce|oyster sauce)\b", re.I)
FLAVOURING = re.compile(r"flavou?ring|flavou?rs?\b|yeast extract|smoke|seasoning|hydrolysed|hydrolyzed|"
                        r"monosodium glutamate|flavour enhancer", re.I)
# v3: smoked spices are spices, not a smoke flavouring
SMOKED_SPICE = re.compile(r"smoked (sea )?(paprika|salt|garlic|chill?i(es)?|chipotle|jalape\w+|(black )?pepper(corns)?)",
                          re.I)


def flavour_term(ing: str):
    return FLAVOURING.search(SMOKED_SPICE.sub(" ", ing or ""))


# v3 sensitivity detail for C: trace meat (<1%) and meat-derived-only (fat/stock/extract/powder/skin/bones)
DERIVED_HIT = re.compile(r"^(lard|suet|tallow|dripping|bone broth|bones?|crackling|pork rind|chicken skin|"
                         r"\w+ (fat|extract|powder|stock))$", re.I)
DERIVED_NEXT = re.compile(r"^\s*(meat\s+)?(fat|stock|extract|powder|skin|bones?|broth|bouillon|dripping|juices?|"
                          r"concentrate|jelly|gelatine|collagen|protein|oil|tallow|lard|rind|base|cubes?)\b", re.I)
PCT_NEXT = re.compile(r"^[^,;\[\]]{0,30}?(\d+(?:[.,]\d+)?)\s*%")


def meat_detail(ingredients: str) -> tuple[bool, bool]:
    """(trace_meat, meat_derived_only) over every meat-word occurrence."""
    text = ANIMAL_NOT_MEAT.sub(" ", NOT_MEAT_PHRASES.sub(" ", NOT_MEAT_PHRASES.sub(" ", ingredients)))
    occ = list(_MEAT_RX.finditer(text))
    if not occ:
        return False, False
    pcts, derived = [], []
    for m in occ:
        after = text[m.end():m.end() + 60]
        p = PCT_NEXT.search(after)
        pcts.append(float(p.group(1).replace(",", ".")) if p else None)
        derived.append(bool(DERIVED_HIT.match(m.group(1)) or DERIVED_NEXT.search(after)))
    trace = all(p is not None and p < 1 for p in pcts)
    return trace, all(derived)


# v3: plant-signal products that are really flavour products (vegan "chicken" stock cubes) -> B with vegan_labelled
B_TYPE_NAME = re.compile(r"\b(stock|stock ?pots?|stock cubes?|cubes|bouillon|gravy|crisps|chips|noodles?|seasoning|"
                         r"sauce|snacks?|puffs|popcorn|mayo|ketchup|dressing|marinade|rub|spice|paste|soup|"
                         r"flavou?r(ed)?)\b", re.I)
# v4: crisps, snacks, noodles, stock, gravy and seasonings are flavour products even when the name has an analogue
# noun ("Smoky Bacon Crisps", "Steak Flavour"): never A, whatever the shelf or label says
FLAVOUR_PRODUCT = re.compile(r"\b(crisps|snacks?|puffs|noodles?|stock|stock ?pots?|cubes|bouillon|seasoning|"
                             r"recipe mix|meal maker|crunch(ies)?|curls|waffle bites)\b", re.I)
# v4: a label claim alone gives A only for a product named as a meat analogue
LABEL_ANALOGUE = re.compile(r"\b(pieces|chunks|fillets?|burgers?|sausages?|mince|nuggets|strips|rashers|slices|"
                            r"escalopes?|goujons|schnitzel|tenders|dippers|meatballs|crown|kievs?)\b", re.I)
ACCOMPANIMENT = re.compile(r"\b(pancakes|wraps|tortillas|buns|stuffing)\b", re.I)
ANALOGUE_NAME = re.compile(r"\b(pieces|chunks|fillets?|burgers?|sausages?|mince|nuggets|strips|bites|meatballs|"
                           r"rashers|slices|kebab|shawarma|goujons|escalopes?|steaks?|wings|drumsticks|crown|"
                           r"pies?|deli|ham|bacon|popcorn chicken|schnitzel|tenders|dippers|grills?|pastry|sandwich|wrap)\b", re.I)


BOILERPLATE = re.compile(
    r"packaged in a protective atmosphere|packed in a protective atmosphere|suitable for (home )?freezing|"
    r"once opened[^.]*|keep refrigerated[^.]*|store in a cool,? dry place[^.]*|produced in the uk|"
    r"produce of [a-z ]+|origin:? [a-z ]+|for allergens[^.]*|see ingredients in bold|"
    r"this product (is|may be)[^.]*|\bn/?a\b|none|not applicable|ingredients?:?", re.I)


# ---------------------------------------------------------------- X: reserved word used in a non-meat sense
ALCOHOL_CAT = re.compile(r"\bbeer|\bwines?\b|spirits|\bcider\b|liqueurs?|\balcohol|\bales?\b|\blager", re.I)
NOT_DRINK_CAT = re.compile(r"cooking|sauce|gravy|ready meal|pie|vinegar", re.I)
ALCOHOL_NAME = re.compile(r"\b(rum|vodka|whisk(e)?y|bourbon|gin|brandy|liqueur|lager|cider|pale ale|ipa|gose|stout)\b"
                          r".*\b\d+(\.\d+)? ?(cl|ml|l|ltr|litre)\b|spirit drink", re.I)
NON_MEAT_NAME = [  # (reason, pattern); the product is X only if no reserved term is left in the name afterwards
    ("eggs", r"\b(duck|goose|geese|quail|hen|chicken|turkey)'?s?'? eggs?\b"),
    ("beef_tomato", r"\bbeef ?(steak )?tomato(es)?\b"),
    ("goats_dairy", r"\bgoats?'?s?'?\b(?=.*\b(milk|cheese|butter|yog\w*|kefir|curd|whey|chavroux)\b)"),
    ("lambs_lettuce", r"\blambs?'?s? lettuce\b"),
    ("steak_cut_potato", r"\bsteak[- ]cut\b|\bsteak (chips|fries|wedges)\b"),
    ("brand_name", r"\bflying goose\b|\bgrey goose\b|\bmonkey shoulder\b|\bwild turkey\b|"
                   r"\bdrumsticks?\b(?=.*(squashies|swizzels|mallows|lolly|lollies|stick ?pack|pops))|"
                   r"(squashies|swizzels).*\bdrumsticks?\b|^chop (garlic|ginger|chilli)\b"),
]
NON_MEAT_NAME = [(r, re.compile(p, re.I)) for r, p in NON_MEAT_NAME]


def non_meat_use(name: str, category: str, hits: list[str]) -> str | None:
    cat = category or ""
    if ALCOHOL_CAT.search(cat) and not NOT_DRINK_CAT.search(cat):
        return f"alcohol (category: {ALCOHOL_CAT.search(cat).group(0)})"
    if ALCOHOL_NAME.search(name or ""):
        return f"alcohol (name: {ALCOHOL_NAME.search(name).group(0)[:30]})"
    if hits:  # a meat ingredient wins over a non-meat reading of the name (e.g. "Carrot Beef Tomato & Potato")
        return None
    rest, why = name or "", []
    for reason, rx in NON_MEAT_NAME:
        if rx.search(rest):
            why.append(reason)
            rest = rx.sub(" ", rest)
    if why and not match_terms(rest):
        return ", ".join(why)
    return None


# ---------------------------------------------------------------- F: fish / seafood (out of scope)
FISH_NAME = re.compile(r"\b(cod|haddock|salmon|tuna|swordfish|ray|hake|pollock|plaice|monkfish|sea ?bass|trout|"
                       r"mackerel|halibut|basa|seabream|sea bream|coley|prawns?|scallops?|squid|lobster|crab|"
                       r"fish|seafood|skate|kingfish|marlin|sardines?|anchov(y|ies))\b", re.I)
FISH_CAT = re.compile(r"\bfish\b|seafood|fishmonger", re.I)
_CUT_RX_TERMS = set(CUTS + OTHER)


def fish_product(name: str, category: str, hits: list[str]) -> str | None:
    """Fish/seafood product whose reserved word is a cut (cod loin, tuna steak, ray wings, cod liver)."""
    if hits:
        return None
    terms = set(match_terms(name or ""))
    if FISH_NAME.search(name or "") and terms and terms <= _CUT_RX_TERMS:
        return f"fish name with cut term: {FISH_NAME.search(name).group(0)} + {', '.join(sorted(terms))}"
    return None


def real_ingredients(ing: str) -> str:
    """Ingredient text with packaging/storage boilerplate removed; '' if nothing substantive is left."""
    rest = BOILERPLATE.sub(" ", ing or "")
    rest = re.sub(r"[\s.,;:()\[\]|-]+", " ", rest).strip()
    return rest if len(rest) >= 3 else ""


def meat_hits(ingredients: str) -> list[str]:
    text = NOT_MEAT_PHRASES.sub(" ", NOT_MEAT_PHRASES.sub(" ", ingredients))  # twice: "Quorn Meat Free Chicken"
    text = ANIMAL_NOT_MEAT.sub(" ", text)
    return sorted({m.group(1).lower() for m in _MEAT_RX.finditer(text)})


LABEL_CLAIM = re.compile(r"\bvegan\b|suitable for vegans|plant[- ]based|meat[- ]free|meat alternative", re.I)


def plant_signal(name, brand, labels, category) -> str | None:
    """v4: A needs an explicit plant-based claim in the name, brand or labels, or a known meat-free brand.
    A vegetarian/vegan shelf category alone is not enough (Walkers Smoky Bacon crisps sit on that shelf).
    'Suitable for vegetarians' is not a claim: flavoured crisps carry it too."""
    if m := PLANT_NAME.search(name or ""):
        return f"name: {m.group(0)}"
    if m := _BRAND_RX.search((brand or "").strip()) or _BRAND_RX.search((name or "").strip()):
        return f"meat-free brand: {m.group(0)}"
    if (m := LABEL_CLAIM.search(labels or "")) and LABEL_ANALOGUE.search(name or "") \
            and not B_TYPE_NAME.search(name or "") and not FLAVOUR_PRODUCT.search(name or ""):
        return f"label: {m.group(0)}"  # labelled vegan/plant-based and named as a meat analogue (burger, pieces...)
    return None


def classify_row(r: dict) -> dict:
    r = {k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}  # NaN -> None
    name, ing = r["page_name"] or "", r["ingredients_text"] or ""
    labels = " ".join(json.loads(r["labels"] or "[]"))
    flags = []
    if re.search(r"suitable for vegetarians?|suitable for vegans?|\bvegan\b|\bvegetarian\b", labels, re.I):
        flags.append("veg_label")
    if ANIMAL_NOT_MEAT.search(ing):
        flags.append("animal_derived_not_meat")
    if FISH.search(ing):
        flags.append("fish_ingredient")
    if re.search(r"\bbeef ?(steak )?tomato", name, re.I):
        flags.append("beef_tomato")  # reserved word used for a vegetable variety
    prod_flags = json.loads(r.get("flags") or "[]")
    has_ing = r["ingredients_status"] == "ok" and bool(real_ingredients(ing)) \
        and "ingredients_mismatch" not in prod_flags  # v4 parse audit: text belongs to another product
    if r["ingredients_status"] == "ok" and not real_ingredients(ing):
        flags.append("ingredients_boilerplate_only")
    hits = meat_hits(ing) if has_ing else []
    ft = flavour_term(ing) if has_ing else None
    if ft:
        flags.append("has_flavouring_term")
    if "goat" in (name or "").lower() and re.search(r"baby milk|infant|follow[- ]on|growing up|toddler milk",
                                                     f"{name} {r['category_path']}", re.I) and not (
            set(hits) - {"goat"}):
        return dict(grp="X", subtype="goats_dairy", reason="non-meat use: goats_dairy (goat milk formula)",
                    flags=flags)

    x = non_meat_use(name, r["category_path"], hits)
    if x:
        return dict(grp="X", subtype=x.split(" ")[0].split(",")[0], reason="non-meat use: " + x, flags=flags)
    f = fish_product(name, r["category_path"], hits)
    if f:
        return dict(grp="F", subtype="fish_out_of_scope", reason=f, flags=flags)

    a = plant_signal(name, r["brand"], labels, r["category_path"])
    if a and hits:
        # v3: a real meat ingredient beats any plant signal (name, brand or category)
        flags.append("A_signal_overridden_by_meat")
        if "veg_label" in flags:
            flags.append("conflict_review")
        a = None
    if a and has_ing and B_TYPE_NAME.search(name) and (not ANALOGUE_NAME.search(name)
                                                       or FLAVOUR_PRODUCT.search(name)):
        # v3 definition (a): A = presented as a meat replacement; vegan flavour products go to B
        flags.append("vegan_labelled")
        a = None
    if a:
        if not has_ing:
            flags.append("no_ingredient_list")  # v4: kept in A on an explicit name/brand claim; reported apart
        return dict(grp="A", subtype=None, reason=a, flags=flags)
    if hits:
        trace, derived = meat_detail(ing)
        if trace:
            flags.append("trace_meat")
        return dict(grp="C", subtype="meat_derived_only" if derived else None,
                    reason="meat ingredient: " + ", ".join(hits[:6]), flags=flags)
    if has_ing and (m := fresh_meat_cat(r["category_path"])) and "veg_label" not in flags \
            and not B_TYPE_NAME.search(name) and not ACCOMPANIMENT.search(name):
        return dict(grp="C", subtype="meat_category", reason="meat category: " + m.group(0), flags=flags)
    if has_ing:
        if FISH.search(ing) and not ft and (FISH_NAME.search(name)
                                                               or FISH_CAT.search(r["category_path"] or "")):
            return dict(grp="F", subtype="fish_out_of_scope", reason="fish product, no meat ingredient", flags=flags)
        if ft:
            return dict(grp="B1", subtype="flavouring", flags=flags,
                        reason="no meat ingredient; flavouring term: " + ft.group(0).lower())
        return dict(grp="B2", subtype="no_flavouring_term", reason="no meat ingredient; no flavouring term",
                    flags=flags)
    if m := fresh_meat_cat(r["category_path"]):
        why = ("ingredient text belongs to another product (parse audit)" if "ingredients_mismatch" in prod_flags
               else "no ingredient list")
        return dict(grp="D", subtype="fresh_meat_no_list", reason=f"{why}; meat category: " + m.group(0), flags=flags)
    why = "fetch/parse error" if r["ingredients_status"] == "parse_error" else "no ingredient list"
    return dict(grp="D", subtype=None, reason=why, flags=flags)


def run():
    conn = db.connect()
    df = pd.read_sql("SELECT * FROM products WHERE segment='food' AND name_verified=1 AND last_fetched IS NOT NULL",
                     conn)
    conn.execute("DELETE FROM classification")
    rows = []
    for r in df.to_dict("records"):
        c = classify_row(r)
        prod_flags = json.loads(r["flags"] or "[]")
        rows.append((r["retailer"], r["product_id"], c["grp"], c["subtype"], c["reason"],
                     json.dumps(sorted(set(prod_flags + c["flags"]))), METHOD_VERSION))
    conn.executemany("INSERT INTO classification VALUES (?,?,?,?,?,?,?)", rows)
    conn.commit()
    from .phase2 import write_logs
    write_logs(conn)
    a = pd.read_sql("""SELECT p.retailer, p.product_id, p.url, p.page_name AS name, p.labels, k.grp, k.reason,
                       substr(p.ingredients_text, 1, 600) AS ingredients FROM classification k
                       JOIN products p USING(retailer, product_id) WHERE k.flags LIKE '%conflict_review%'""", conn)
    a.to_csv("out/A_conflicts.csv", index=False)
    nl = pd.read_sql("""SELECT p.retailer, p.product_id, p.url, p.page_name AS name, p.brand, p.labels, p.category_path,
                        k.reason FROM classification k JOIN products p USING(retailer, product_id)
                        WHERE k.grp='A' AND k.flags LIKE '%no_ingredient_list%'""", conn)
    nl.to_csv("out/A_no_list.csv", index=False)
    print(f"classified {len(rows)} products ({METHOD_VERSION})")


if __name__ == "__main__":
    run()
