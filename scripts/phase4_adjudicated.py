"""Phase 4c: apply the resolved labels of the first blind review (seed 20261214) and score classifier versions.

Ground truth = the LLM-proposed label recorded for the 20 disagreements; for the other 280 rows the classifier and blind reviewer
agreed, and that agreed label is used. Writes out/handcheck_adjudicated.csv.
"""
import sqlite3
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402

import pandas as pd

ADJ = {**{i: "C" for i in "H007 H077 H107 H108 H140 H185 H198 H266 H271 H282".split()},
       **{i: "B2" for i in "H016 H218 H223".split()}, **{i: "out_of_scope" for i in "H031 H067 H245".split()},
       **{i: "B1" for i in "H116 H267 H226 H239".split()}}
NOTES = {"H282": "trace_meat", "H226": "vegan_labelled", "H239": "vegan_labelled",
         "H116": "verified B1 on full ingredient text (yeast extract at ~char 420)",
         "H267": "verified B1 on full ingredient text (flavouring at ~char 560)"}
s = pd.read_csv("out/handcheck_sample.csv").merge(
    pd.read_csv("out/handcheck_answers.csv")[["id", "product_id"]], on="id")
assert set(s.id[~s.agree]) == set(ADJ)
s["truth"] = s.apply(lambda r: ADJ.get(r.id, r.llm_group), axis=1)
s["truth_source"] = s.id.map(lambda i: "llm_proposed_label" if i in ADJ else "classifier_and_blind_review_agree")
s["truth_note"] = s.id.map(NOTES).fillna("")
k = pd.read_sql("SELECT retailer, product_id, grp, flags AS v3_flags FROM classification", db.open_existing())
k["product_id"] = k.product_id.astype(str)
s["product_id"] = s.product_id.astype(str)
s = s.merge(k, on=["retailer", "product_id"], how="left")
s["v3"] = s.grp.map(lambda g: {"F": "fish_out_of_scope", "X": "out_of_scope"}.get(g, g))
s["v3_correct"] = s.v3 == s.truth
s[["id", "retailer", "product_id", "url", "name", "classifier", "llm_group", "truth", "truth_source", "truth_note",
   "v3", "v3_flags", "v3_correct"]].rename(columns={"classifier": "v2_classifier", "llm_group": "blind_llm"}).to_csv(
    "out/handcheck_adjudicated.csv", index=False)
print("v2 correct:", int((s.classifier == s.truth).sum()), "/ 300;  v3 correct:", int(s.v3_correct.sum()), "/ 300")
print(s[~s.v3_correct][["id", "name", "truth", "v3"]].to_string(index=False))
for i in ["H282", "H226", "H239"]:
    print(i, s[s.id == i][["v3", "v3_flags"]].values.tolist())
