# UK Meat Word Index

![Python 3.12](https://img.shields.io/badge/python-3.12-257de0) ![Code: MIT](https://img.shields.io/badge/code-MIT-00b894) ![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-f47230)

**Smoky bacon crisps with no bacon. Chicken noodles with no chicken. How common are they?**

This project looked at 8,797 product listings from Tesco, Asda, Morrisons and Sainsbury's whose names use a meat word such as *beef*, *chicken*, *bacon* or *steak*. It read each ingredient list and checked whether the product contains meat.

**The answer: 9.8% contain no meat ingredient and are not plant-based substitutes either.** They are mostly noodles, sauces and crisps.

[Full report](REPORT.md) · [Dataset (CSV)](out/public/uk_meat_word_index_dataset_public.csv) · [Data dictionary](out/data_dictionary.md)

![Share of listings in groups A, B1 and B2, by retailer](out/charts/01_headline_share_by_retailer.png)

## How listings are grouped

| Group | Meaning | Example | Listings | Share |
|---|---|---|---|---|
| **A** | Plant-based substitute | ASDA OMV! Plant Based by 2 No Chicken Kievs | 224 | 2.5% |
| **B1** | No meat ingredient, named for a flavour | Walkers Smoky Bacon Multipack Crisps | 748 | 8.5% |
| **B2** | No meat ingredient, named for a dish or use | Patak's Indian Butter Chicken Curry Sauce | 113 | 1.3% |
| **C** | Contains meat | ASDA Chicken & Gravy Puff Pastry Pie | 7,712 | 87.7% |

Counts are product listings with an ingredient list, so a product sold at two retailers counts twice. Fresh meat with no ingredient list is left out. Counting those 999 listings as C would lower the 9.8% to 8.8%.

## Key findings

### Noodles, sauces and crisps make up most of group B

![Group B by product type](out/charts/03_B_by_category.png)

### "Chicken" is by far the most used word

It appears in 536 of the 861 group B names.

![Group B by meat word](out/charts/04_B_by_term.png)

### The result depends on what counts as meat

Under the strict definition used above, meat fat, stock, extract and powder all count as meat. If they don't count, group B rises from 9.8% to 13.7%.

![Group B under the strict and loose definitions](out/charts/08_strict_vs_loose_range.png)

More charts, including the top 20 brands, are in [`out/charts/`](out/charts/).

## How it was built

Each retailer needed a different way to find products. Recon came first: one or two pages per site, noting where every field lives.

![Where each field lives, from the recon notes](docs/screenshots/02_field_map.png)

Every request went into a SQLite log, and every page was cached on disk. When the 41,409-page Tesco run was killed halfway through, the restart skipped what was already done.

![The resumed Tesco run](docs/screenshots/06_bulk_run.png)

![Every request by retailer and HTTP status](docs/screenshots/05_status_codes.png)

## Use the data

The dataset has one row per listing. The main columns look like this:

| retailer | name | group | reason |
|---|---|---|---|
| asda | Walkers Smoky Bacon Multipack Crisps 6x25g | B1 | no meat ingredient; flavouring term: seasoning |
| asda | Patak's Indian Butter Chicken Curry Sauce 450g | B2 | no meat ingredient; no flavouring term |
| asda | ASDA Chicken & Gravy Puff Pastry Pie 500g | C | meat ingredient: chicken, chicken fat, chicken stock |

The file also has listings outside the 8,797, such as pet food and fish. To get the headline set, keep the rows in groups A, B1, B2 and C. Ingredient text and prices are not included.

## Run the code

You need Python 3.12 and Bash (Git Bash on Windows).

```bash
./run.sh setup   # create .venv and install requirements
./run.sh test    # run the tests; no data or API key needed
```

![Fresh clone, setup and tests](docs/screenshots/01_setup_and_tests.png)

<details>
<summary><b>Collect the data again</b></summary>

The raw pages and the database (`data/study.db`) are not in this repository because they hold ingredient text and prices. You can rebuild them with your own [ScrapeOps](https://scrapeops.io/) API key, which the fetcher uses as its proxy. A full run is about 51,000 requests (about 51,000 credits). It creates a new snapshot, so the counts will differ.

```bash
cp .env.example .env  # then add your key

# fetch pages: costs credits, can be stopped and resumed
./run.sh phase1       # find candidate listings
./run.sh phase2       # fetch their product pages
./run.sh phase2b      # fetch the full Tesco catalogue

# analyse the stored pages
./run.sh parseaudit   # check the parsed ingredients
./run.sh phase3       # classify and summarise
./run.sh shares       # share of food range (Tesco, Asda)
./run.sh phase5       # tables, charts and dataset
```

The analysis steps need `data/study.db` and stop with a clear message if it is missing. `v4recheck` also needs review files that are not distributed. Set the number of parallel requests with `CONCURRENCY` in `.env` (default 150, maximum 200).

</details>

<details>
<summary><b>Repository structure</b></summary>

| Path | What it is |
|---|---|
| `REPORT.md` | Findings, method, validation and limits |
| `out/public/` | Public dataset |
| `out/phase5/` | Summary tables |
| `out/charts/` | Charts |
| `src/umwi/` | Fetcher, parsers and the rule-based classifier |
| `scripts/` | Analysis and review scripts |
| `tests/` | Unit tests |
| `run.sh` | Runs every step |

</details>

## Limits

- This is a snapshot from 12–14 December 2026. Names and recipes change.
- Ocado is not covered, and Sainsbury's coverage is partial.
- The classifier uses rules, so some borderline listings may be in the wrong group. In an LLM-assisted blind review, it matched the reviewer on 97.6% of 170 listings.
- The study describes how names are used today. It does not say any product will be banned or renamed.

The [report](REPORT.md#limits) has the full list.

## Licence

Code is [MIT](LICENSE). The dataset, summary tables and charts are [CC BY 4.0](LICENSE-DATA.md).
