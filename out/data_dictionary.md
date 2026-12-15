# Data dictionary: out/public/uk_meat_word_index_dataset_public.csv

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
