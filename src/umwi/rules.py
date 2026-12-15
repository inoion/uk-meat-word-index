"""Transparent rule lists: segments (non-food / pet food / fresh meat), own label, flavour words,
"may contain" split. Every list here is reported in README."""
from __future__ import annotations

import re

# ---------------------------------------------------------------- segments (by category path)
# Category text = breadcrumbs / category path joined with " > ", lower-cased.
PET_CAT = re.compile(r"\bpet(s)?\b|cat food|dog food|cat & kitten|dog & puppy|\bkitten|\bpuppy|cat treats|dog treats|"
                     r"cat litter|bird food|small animal|\bpetcare|pet food|cat-food|dog-food", re.I)
NONFOOD_CAT = re.compile(
    r"health ?& ?beauty|toiletries|beauty|hair ?care|shampoo|conditioner|skin ?care|bathroom|bath & shower|shower gel|deodorant|"
    r"dental|oral care|shaving|cosmetic|make ?up|fragrance|sanitary|feminine|period|incontinence|"
    r"household|cleaning|toilet (roll|cleaner|tissue)|laundry|washing (up|powder|liquid)|dishwasher|bin bags|air freshener|kitchen roll|"
    r"medicine|pharmacy|first aid|vitamin|supplement|wellbeing|sexual health|"
    r"baby (toiletries|changing|accessor)|nappies|nappy|wipes|"
    r"home ?& ?(garden|ents|furniture)|gardening|garden furniture|\bdiy\b|kitchenware|cookware|tableware|homeware|food storage|"
    r"\btoys?\b|board games|clothing|f&f|\bgeorge\b|electrical|stationery|cards|gift wrap|party (supplies|decorations)|"
    r"marketplace|candles|batteries|light ?bulbs|tobacco|vaping|e-cig|"
    # home, textiles, garden, toys, baby equipment (seen in Phase 2 samples)
    r"glasses|tumbler|hiball|ornaments?|\bvases?\b|\bdecor\b|bedding|pillows|duvet|blankets|throws|"
    r"\btowels\b|face cloths|bed sheets|cot sheets|lighting|fertilis|plant food|garden outdoor|"
    r"action figures|playsets|blenders|juicers|roasting tins|baby bottles|bottles and feeding|maternity|"
    r"everyday essentials|healthcare|fever|gift shop|gifts for (her|him)|nursery|pushchair|car seats|"
    # Phase 3 review leaks: books, decorations, bakeware, baby feeding, appliances, outdoor, pain relief
    r"\bbooks\b|christmas tree decorations|baubles? (&|and) lights|baking tins|cake tins?|breast ?feeding|"
    r"breast pads|dummies|teething|mum to be|kitchen appliances|camping|travel leisure|fitness accessories|"
    r"pain relief|rubs gel pads", re.I)
# Categories that are food even if a non-food word appears (e.g. "Christmas party food", "bathers"?)
FOOD_OVERRIDE = re.compile(r"party food|food cupboard|baby food|baby & toddler food|baby milk|kids food", re.I)

FRESH_MEAT_CAT = re.compile(
    r"fresh meat|meat ?& ?poultry|meat ?& ?fish|meat, fish|butcher|poultry|fresh chicken|fresh beef|fresh pork|"
    r"fresh lamb|fresh turkey|\bbeef\b|\bpork\b|\blamb\b|\bchicken\b|\bturkey\b|\bduck\b|bacon|gammon|"
    r"sausages|mince|steaks?|joints|frozen meat|frozen poultry|offal|\bgame\b", re.I)
def fresh_meat_cat(cat_text: str):
    """FRESH_MEAT_CAT on the last two breadcrumb levels only: top-level aisles such as Asda's
    'meat poultry fish > dairy eggs > ... goats milk' must not tag dairy as fresh meat."""
    tail = " > ".join([x.strip() for x in re.split(r">", cat_text or "") if x.strip()][-2:])
    return FRESH_MEAT_CAT.search(tail)


PLANT_CAT = re.compile(r"vegan|vegetarian|meat[- ]?free|plant[- ]based|meat alternative", re.I)


def category_segment(cat_text: str) -> tuple[str, str | None]:
    """Return (segment, reason). segment in food / pet_food / nonfood."""
    t = cat_text or ""
    if PET_CAT.search(t):
        return "pet_food", f"category: {PET_CAT.search(t).group(0)}"
    if NONFOOD_CAT.search(t) and not FOOD_OVERRIDE.search(t):
        return "nonfood", f"category: {NONFOOD_CAT.search(t).group(0)}"
    return "food", None


# Name-level backstop: applied when the category check says food (categories can be generic, e.g. offers shelves).
NONFOOD_NAME = re.compile(r"shampoo|conditioner|toilet (cleaner|gel|duck)|\bbleach\b|sanitary|towels? .*wings|"
                          r"\bwings\b.*towels?|liners|cod liver oil|capsules|softgels|multivitamins?|"
                          r"\bduck tape\b|candle|dog toy|cat toy|rubber duck|hand (wash|care)|shower (gel|kit)|"
                          r"body (wash|lotion|spray)|bath (soak|salts|bomb)|gift set|cooling gel|chicken pox|"
                          r"breast pump|nipple|plush|soft toy|mugs? set|cushion|vase\b|chop(ping)? board|breast pads?|soothers?|"
                          r"heat patch|shoulder bag|\bbath duck\b|maxi pads|pads plus wings|storage bags|"
                          r"milk collector|\bhardback\b|\bpaperback\b|colou?ring book|\bbauble\b(?!.*\d+ ?g\b)|"
                          r"\bchop & whip\b", re.I)
PET_NAME = re.compile(r"\b(cat|dog|kitten|puppy|pet)\b.*\b(food|treats?|chews?|pouches|biscuits|meal|kibble)\b|"
                      r"\bwet (cat|dog) food\b|\bdry (cat|dog) food\b|dentastix|whiskas|felix|pedigree|"
                      r"gourmet perle|sheba|webbox|harringtons|james wellbeloved|purina|iams\b|lily's kitchen", re.I)


def name_segment(name: str) -> tuple[str, str | None]:
    if PET_NAME.search(name or ""):
        return "pet_food", f"name: {PET_NAME.search(name).group(0)}"
    if NONFOOD_NAME.search(name or ""):
        return "nonfood", f"name: {NONFOOD_NAME.search(name).group(0)}"
    return "food", None


def segment(cat_text: str, name: str) -> tuple[str, str | None]:
    seg, why = category_segment(cat_text)
    if seg != "food":
        return seg, why
    # name backstop always applies for pet food & obvious non-food (category can be a generic "offers" shelf)
    return name_segment(name)


# ---------------------------------------------------------------- own label
OWN_LABEL = {
    "tesco": r"^tesco\b|^tesco finest|^finest\b|^stockwell|^ms molly|^eastman|^woodside farms|^willow farms|"
             r"^creamfields|^grower'?s harvest|^hearty food co|^h ?w ?nevill|^boswell farms|^redmere farms|"
             r"^nightingale farms|^suntrail farms|^rosedene farms|^plant chef|^wicked kitchen|^market street|^bay fishmongers",
    "sainsburys": r"^sainsbury'?s|^by sainsbury'?s|^taste the difference|^stamford street|^so organic|^be good to yourself|"
                  r"^plant pioneers|^hubbard'?s|^sainsburys",
    "asda": r"^asda\b|^exceptional|^extra special|^just essentials|^plant based by asda|^farm stores|^butcher'?s selection|"
            r"^asda's|^oaklands|^smart price|^organic by asda",
    "morrisons": r"^morrisons|^the best\b|^savers\b|^v taste|^market street|^morrisons'?s|^nutmeg|^m savers|^morrisons plant revolution",
}


def is_own_label(retailer: str, brand: str | None, name: str | None) -> bool:
    rx = re.compile(OWN_LABEL[retailer], re.I)
    return bool(rx.search((brand or "").strip()) or rx.search((name or "").strip()))


# ---------------------------------------------------------------- flavour word
FLAVOUR_WORD = re.compile(r"\bflavou?r(ed|s)?\b|\bflavor(ed|s)?\b", re.I)


def name_has_flavour_word(name: str | None) -> bool:
    return bool(FLAVOUR_WORD.search(name or ""))


# ---------------------------------------------------------------- may contain / allergy split
MAY_CONTAIN = re.compile(
    r"(may contain|may also contain|may be present|not suitable for (?:those|people|customers) with|"
    r"made (?:in|on) (?:a )?(?:factory|site|premises|equipment|a line)|produced in a (?:factory|kitchen)|"
    r"manufactured (?:in|on)|packed in a factory|recipes? (?:are|is) made in|"
    r"allergy advice|for allergens|allergens?,? (?:including cereals )?(?:see|are|in bold)|"
    r"see ingredients in bold|including cereals containing gluten, see)", re.I)


def split_may_contain(ing: str | None) -> tuple[str | None, str | None]:
    """Return (ingredients without allergy/may-contain text, the removed text)."""
    if not ing:
        return ing, None
    m = MAY_CONTAIN.search(ing)
    if not m:
        return ing, None
    # cut at the start of the sentence containing the marker
    start = max(ing.rfind(".", 0, m.start()), ing.rfind(";", 0, m.start()))
    start = start + 1 if start >= 0 else m.start()
    head, tail = ing[:start].strip(" .;"), ing[start:].strip()
    if len(head) < 3:  # marker at very start: keep everything after first sentence as ingredients
        return ing, None
    return head, tail
