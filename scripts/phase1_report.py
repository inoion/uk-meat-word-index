"""Phase 1 summary tables -> out/phase1_*.csv and stdout."""
import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from umwi.terms import TERMS  # noqa: E402

c = db.open_existing()
p = pd.read_sql("select * from products", c)
p["terms"] = p.matched_terms.map(json.loads)
p["ambiguous"] = p["flags"].str.contains("ambiguous_term")

by_r = p.groupby("retailer").agg(candidates=("product_id", "size"), ambiguous_flagged=("ambiguous", "sum"))
src = p.pivot_table(index="retailer", columns="match_source", values="product_id", aggfunc="count", fill_value=0)
by_r = by_r.join(src)
sizes = json.load(open("out/sitemap_catalogue_sizes.json"))
by_r["sitemap_catalogue"] = by_r.index.map(lambda r: sizes.get(r))
print(by_r.to_string(), "\n")
by_r.to_csv("out/phase1_by_retailer.csv")

ex = p.explode("terms")
bt = ex.pivot_table(index="terms", columns="retailer", values="product_id", aggfunc="count", fill_value=0)
bt = bt.reindex(TERMS, fill_value=0)
bt["total"] = bt.sum(axis=1)
print(bt.to_string(), "\n")
bt.to_csv("out/phase1_by_term.csv")

sl = pd.read_sql("select retailer, count(*) pages, sum(stopped_reason='max depth') max_depth_hits from search_log group by retailer", c)
print(sl.to_string(), "\n")
cr = pd.read_sql("select retailer, count(*) requests, sum(credits) credits, sum(status not between 200 and 298) failed from fetch_log group by retailer", c)
print(cr.to_string())
print("TOTAL credits:", cr.credits.sum())
