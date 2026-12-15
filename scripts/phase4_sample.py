"""Phase 4a: stratified blind sample for an LLM-assisted blind review.

Writes
  out/handcheck_blind.csv    - what the reviewer sees: NO classifier group, reason or classifier flags
  out/handcheck_answers.csv  - the classifier's answers for the same ids (kept apart from the blind file)
  out/handcheck_seed.txt     - the random seed and the stratum sizes
Strata: B1 100, B2 60, A 50, C 60, plus 30 spread across the ambiguous terms (any group, not already drawn).
"""
import json
import random
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from umwi import db  # noqa: E402
from umwi.terms import AMBIGUOUS  # noqa: E402

SEED = 20261214
STRATA = {"B1": 100, "B2": 60, "A": 50, "C": 60}
N_AMBIG = 30
OUT = Path("out")

c = db.open_existing()
d = pd.read_sql("""SELECT p.retailer, p.product_id, p.url, p.page_name AS name, p.brand, p.category_path,
                          p.ingredients_text, p.labels, p.matched_terms, k.grp, k.subtype, k.reason,
                          k.flags AS classifier_flags
                   FROM products p JOIN classification k USING(retailer, product_id)""", c)
d["terms"] = d.matched_terms.map(lambda s: json.loads(s or "[]"))
d["amb_terms"] = d.terms.map(lambda t: sorted(set(t) & AMBIGUOUS))

rng = random.Random(SEED)
picked, stratum = [], {}
for g, n in STRATA.items():
    pool = sorted(d.index[d.grp == g].tolist())
    take = rng.sample(pool, min(n, len(pool)))
    picked += take
    stratum.update({i: g for i in take})

# ambiguous: round-robin over the ambiguous terms so the 30 rows are spread across terms
left = d[~d.index.isin(picked) & d.amb_terms.map(bool)]
by_term = {t: sorted(left.index[left.amb_terms.map(lambda a: t in a)].tolist()) for t in sorted(AMBIGUOUS)}
for t in by_term:
    rng.shuffle(by_term[t])
amb = []
while len(amb) < N_AMBIG and any(by_term.values()):
    for t in sorted(by_term):
        while by_term[t] and by_term[t][0] in amb:
            by_term[t].pop(0)
        if by_term[t] and len(amb) < N_AMBIG:
            amb.append(by_term[t].pop(0))
picked += amb
stratum.update({i: "ambiguous_term" for i in amb})

s = d.loc[picked].copy()
s["stratum"] = s.index.map(stratum)
s = s.sample(frac=1, random_state=SEED).reset_index(drop=True)  # shuffle so groups are not clustered
s["id"] = [f"H{i + 1:03d}" for i in range(len(s))]


def flags(row):
    f = []
    if row.amb_terms:
        f.append("ambiguous_term")
    return ";".join(f)


blind = pd.DataFrame({
    "id": s.id, "retailer": s.retailer, "url": s.url, "name": s.name, "brand": s.brand,
    "breadcrumbs": s.category_path,
    "ingredients_snippet": s.ingredients_text.fillna("").str.slice(0, 400),
    "labels": s.labels.map(lambda x: "; ".join(json.loads(x or "[]"))),
    "matched_term": s.terms.map(lambda t: ", ".join(t)),
    "flags": s.apply(flags, axis=1),
})
blind.to_csv(OUT / "handcheck_blind.csv", index=False)
s[["id", "retailer", "product_id", "stratum", "grp", "subtype", "reason", "classifier_flags"]].rename(
    columns={"grp": "classifier_group"}).to_csv(OUT / "handcheck_answers.csv", index=False)
(OUT / "handcheck_seed.txt").write_text(
    f"seed={SEED}\nstrata={json.dumps({**STRATA, 'ambiguous_term': N_AMBIG})}\n"
    f"drawn={json.dumps(s.stratum.value_counts().to_dict())}\n"
    f"ambiguous_terms_drawn={json.dumps(s[s.stratum == 'ambiguous_term'].amb_terms.map(lambda a: a[0]).value_counts().to_dict())}\n"
    f"ambiguous_groups_drawn={json.dumps(s[s.stratum == 'ambiguous_term'].grp.value_counts().to_dict())}\n")
print((OUT / "handcheck_seed.txt").read_text())
print(f"blind rows: {len(blind)}")
