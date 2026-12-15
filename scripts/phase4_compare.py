"""Phase 4b: compare the blind LLM labels with the classifier (LLM-assisted blind review).

Inputs : out/handcheck_blind.csv, out/handcheck_answers.csv, out/handcheck_llm_labels.csv
Outputs: out/handcheck_agreement.csv, out/handcheck_confusion.csv, out/handcheck_error_patterns.csv,
         out/handcheck_disagreements.csv (all disagreements + 50 random agreeing rows; my_group / my_notes blank),
         out/handcheck_sample.csv (all 300 rows merged, for the record)
"""
import math
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from umwi.classify import meat_hits  # noqa: E402

pd.set_option("display.width", 220)
OUT = Path("out")
# usage: phase4_compare.py [handcheck|reval]   (round 1: 400-char snippet; round 2: full text up to 2,000 chars)
PREFIX = sys.argv[1] if len(sys.argv) > 1 else "handcheck"
SEED = 20261214 if PREFIX == "handcheck" else 20261215
SNIP = 400 if PREFIX == "handcheck" else 2000
CODE = {"F": "fish_out_of_scope", "X": "out_of_scope"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"),) * 2
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(100 * (centre - half), 1), round(100 * (centre + half), 1)


blind = pd.read_csv(OUT / f"{PREFIX}_blind.csv")
if "ingredients" in blind and "ingredients_snippet" not in blind:
    blind["ingredients_snippet"] = blind.ingredients
ans = pd.read_csv(OUT / f"{PREFIX}_answers.csv")
llm = pd.read_csv(OUT / f"{PREFIX}_llm_labels.csv")
assert len(llm) == len(blind) and set(llm.id) == set(blind.id), "label file does not cover every id"
m = blind.merge(ans, on=["id", "retailer"]).merge(llm, on="id")
m["classifier"] = m.classifier_group.map(lambda g: CODE.get(g, g))
m["agree"] = m.classifier == m.llm_group

# meat word that appears only after the 400-char snippet: the reviewer could not have seen it
c = db.open_existing()
full = pd.read_sql("SELECT retailer, product_id, ingredients_text FROM products", c)
m = m.merge(full, on=["retailer", "product_id"], how="left")
m["meat_after_snippet"] = m.ingredients_text.fillna("").map(
    lambda t: bool(meat_hits(t)) and not meat_hits(t[:SNIP]))

# ---- agreement per classifier group
rows = []
for g, sub in list(m.groupby("classifier")) + [("ALL", m)]:
    k, n = int(sub.agree.sum()), len(sub)
    lo, hi = wilson(k, n)
    rows.append(dict(classifier_group=g, n=n, agree=k, agreement_pct=round(100 * k / n, 1), wilson95_lo=lo,
                     wilson95_hi=hi))
ag = pd.DataFrame(rows)
# per stratum too (the ambiguous stratum mixes groups)
srows = []
for g, sub in m.groupby("stratum"):
    k, n = int(sub.agree.sum()), len(sub)
    lo, hi = wilson(k, n)
    srows.append(dict(stratum=g, n=n, agree=k, agreement_pct=round(100 * k / n, 1), wilson95_lo=lo, wilson95_hi=hi))
st = pd.DataFrame(srows)
cm = pd.crosstab(m.classifier, m.llm_group, rownames=["classifier"], colnames=["llm"], margins=True)
print("== Agreement by classifier group (Wilson 95% CI)\n", ag.to_string(index=False), "\n")
print("== Agreement by sample stratum\n", st.to_string(index=False), "\n")
print("== Confusion matrix (rows = classifier, columns = blind LLM label)\n", cm.to_string(), "\n")

# ---- error patterns
dis = m[~m.agree].copy()
pat = dis.groupby(["classifier", "llm_group"]).agg(
    n=("id", "size"), meat_after_snippet=("meat_after_snippet", "sum"),
    low_conf=("llm_confidence", lambda s: (s == "low").sum()),
    examples=("name", lambda s: " | ".join(s.head(3)))).reset_index().sort_values("n", ascending=False)
print("== Disagreement patterns\n", pat.to_string(index=False), "\n")

ag.to_csv(OUT / f"{PREFIX}_agreement.csv", index=False)
st.to_csv(OUT / f"{PREFIX}_agreement_by_stratum.csv", index=False)
cm.to_csv(OUT / f"{PREFIX}_confusion.csv")
pat.to_csv(OUT / f"{PREFIX}_error_patterns.csv", index=False)

cols = ["row_type", "id", "retailer", "url", "name", "brand", "breadcrumbs", "ingredients_snippet", "labels",
        "matched_term", "classifier", "reason", "llm_group", "llm_confidence", "llm_note", "meat_after_snippet",
        "my_group", "my_notes"]
dis["row_type"] = "disagreement"
agree_s = m[m.agree].sample(n=min(50, int(m.agree.sum())), random_state=SEED).copy()
agree_s["row_type"] = "agreement_check"
out = pd.concat([dis, agree_s])
out["my_group"], out["my_notes"] = "", ""
out[cols].to_csv(OUT / f"{PREFIX}_disagreements.csv", index=False)
m2 = m.copy()
m2["my_group"], m2["my_notes"] = "", ""
m2[[c for c in cols if c != "row_type"] + ["stratum", "agree"]].to_csv(OUT / f"{PREFIX}_sample.csv", index=False)
print(f"disagreements: {len(dis)}; agreement rows for sanity check: {len(agree_s)}")
