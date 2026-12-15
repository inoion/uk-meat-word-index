# UK Meat Word Index

How many UK supermarket products use a meat word in their name, and how many of those contain no meat? This ScrapeOps data study collected product listings from Tesco, Asda, Morrisons and Sainsbury's whose names use one of 31 reserved meat words (such as beef, chicken, bacon and steak), read each published ingredient list, and sorted the listings into plant-based substitutes, meat-free products named for a flavour or dish, and products that contain meat. The data was collected with the [ScrapeOps Proxy API](https://scrapeops.io/) on 12–14 December 2026. The full findings are in [REPORT.md](REPORT.md).

## Headline result

| Group | What it is | Listings | Share |
|---|---|---|---|
| A | Plant-based substitute | 224 | 2.5% |
| B1 | No meat ingredient, flavour-named | 748 | 8.5% |
| B2 | No meat ingredient, named for a dish or use | 113 | 1.3% |
| C | Contains meat | 7,712 | 87.7% |

**Group B (B1 + B2) is 9.8% of listings under the strict definition and 13.7% under the loose one.**

- **Strict (primary):** no meat-derived ingredient. Meat fat, stock, extract, powder, skin and bones count as meat.
- **Loose:** no meat tissue. The product may contain meat fat, extract or powder.

> **Base: N = 8,797 product listings with an ingredient list.** A product sold at several retailers counts once per
> retailer. Fresh meat with no list is outside the base; including those 999 listings as C would give a strict B
> share of 8.8%.

![Share of listings in groups A, B1 and B2, by retailer](out/charts/01_headline_share_by_retailer.png)

## Repository structure

| Path | What it is |
|---|---|
| `REPORT.md` | Findings, method, validation and limits |
| `out/public/uk_meat_word_index_dataset_public.csv` | Public dataset, one row per listing: URL, group, reason, flags (no ingredient text or prices) |
| `out/data_dictionary.md` | [Data dictionary](out/data_dictionary.md): what each column means |
| `out/phase5/` | Summary tables (CSV) |
| `out/charts/` | Nine charts (PNG) |
| `src/umwi/` | Fetcher, retailer parsers, term matching and the rule-based classifier (`classify.py`, v4) |
| `scripts/` | Reports, review samples, parse audit and analysis |
| `tests/` | Unit tests on hand-written synthetic strings |
| `run.sh` | Entry point for every step |

## What runs from this repository alone

| Works from a fresh clone | Needs `data/study.db` | Needs files that are not distributed |
|---|---|---|
| `setup`, `test` | `parseaudit` (also needs `data/raw/`), `phase3`, `shares`, `phase5` | `v4recheck` (the review files) |

The database and the raw pages hold ingredient text and prices, so they are not distributed. Without the database,
these steps stop with a clear message. You can rebuild it with your own ScrapeOps key (next section). To use the
results without re-fetching, start from `out/public/` and `out/phase5/`.

## Reproduce with your own ScrapeOps key

You need Python 3.12, Bash (Git Bash on Windows) and a ScrapeOps API key. The full run used about **51,000 plain
requests, or about 51,000 credits**. It is a new snapshot, so counts will differ from the December 2026 results.

```bash
./run.sh setup        # create .venv and install requirements
cp .env.example .env  # then add your key

# fetching: costs credits; resumable, and cached pages are not fetched again
./run.sh phase1       # find candidate listings (search and sitemaps)
./run.sh phase2       # product pages for the candidates
./run.sh phase2b      # full Tesco catalogue

# analysis: runs from the stored data
./run.sh parseaudit   # re-parse ingredients, flag text that belongs to another product
./run.sh phase3       # classify and summarise
./run.sh shares       # share of food range (Tesco, Asda)
./run.sh phase5       # tables, charts, dataset
```

- **Concurrency** is read from `CONCURRENCY` in `.env` (default 150, maximum 200). Set it to what your plan allows.
- **Paid proxy options** such as `render_js` are blocked unless you set `UMWI_ALLOW_PAID`. The study used none.

## Tests

```bash
./run.sh test
```

The tests need no API key and no data. They cover term matching, the classification rules and the missing-database check.

## Limits

- The study describes how names are used today. It does not say that any product will be banned or renamed.
- Ocado is excluded and Sainsbury's coverage is partial.
- The classifier is rule-based. An LLM-assisted blind review agreed with it on 93.3% of 300 listings (v2) and, after fixes, on 97.6% of 170 new ones (v3). The published v4 adds small fixes from that second round.

See [REPORT.md](REPORT.md#limits) for the full list.

## Licence

- **Code:** MIT (see [LICENSE](LICENSE)).
- **Data:** CC BY 4.0 for `out/public/`, `out/phase5/` and `out/charts/` only (see [LICENSE-DATA.md](LICENSE-DATA.md)). Raw ingredient text and prices are not distributed.

## How to cite

> ScrapeOps (2026). *UK Meat Word Index* [data set and code]. Data collected 12–14 December 2026. CC BY 4.0 (data), MIT (code).

Please include a link to this repository.
