"""v4 freeze check (no new blind sample): score v4 against the adjudicated first sample (300) and the round-2 sample
(170; truth = blind label, with the user's decisions for the 4 disagreements). Writes out/v4_recheck.csv."""
import sqlite3
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402

import pandas as pd

R2_DECIDED = {"R031": "B1", "R032": "A", "R088": "D", "R134": "B1"}  # user decisions, 2026-12-14
MAP = {"F": "fish_out_of_scope", "X": "out_of_scope"}
k = pd.read_sql("SELECT retailer, product_id, grp, reason, flags FROM classification", db.open_existing())
k["product_id"] = k.product_id.astype(str)
k["v4"] = k.grp.map(lambda g: MAP.get(g, g))

h = pd.read_csv("out/handcheck_adjudicated.csv", dtype={"product_id": str})[["id", "retailer", "product_id", "name",
                                                                              "truth"]]
h["set"] = "round1_adjudicated"
r = pd.read_csv("out/reval_sample.csv").merge(pd.read_csv("out/reval_answers.csv", dtype={"product_id": str})[
    ["id", "product_id"]], on="id")
r["truth"] = r.apply(lambda x: R2_DECIDED.get(x.id, x.llm_group), axis=1)
r["set"] = "round2_reval"
s = pd.concat([h, r[["id", "retailer", "product_id", "name", "truth", "set"]]]).merge(
    k[["retailer", "product_id", "v4", "reason", "flags"]], on=["retailer", "product_id"], how="left")
s["v4_correct"] = s.v4 == s.truth
s.to_csv("out/v4_recheck.csv", index=False)
print(s.groupby("set").v4_correct.agg(["sum", "count"]))
print(s[~s.v4_correct][["set", "id", "name", "truth", "v4", "reason"]].to_string(index=False))
