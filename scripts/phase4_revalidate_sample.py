"""Phase 4d: NEW blind sample to re-validate classifier v3 (after the round-1 disagreements were resolved).

Seed 20261215. Strata: 20 rows whose group changed v2 -> v3 (spread across change types), then B1 50, B2 40, A 30,
C 30 drawn from the rest. Rows already reviewed in round 1 are excluded. The reviewer gets the FULL ingredient text
(up to 2,000 characters). Writes out/reval_blind.csv, out/reval_answers.csv, out/reval_seed.txt.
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

SEED = 20261215
STRATA = {"B1": 50, "B2": 40, "A": 30, "C": 30}
N_CHANGED = 20
OUT = Path("out")
c = db.open_existing()
d = pd.read_sql("""SELECT p.retailer, p.product_id, p.url, p.page_name AS name, p.brand, p.category_path,
                          p.ingredients_text, p.labels, p.matched_terms, k.grp, k.subtype, k.reason, k.flags,
                          v2.grp AS v2_grp
                   FROM products p JOIN classification k USING(retailer, product_id)
                   LEFT JOIN classification_v2 v2 USING(retailer, product_id)""", c)
d["product_id"] = d.product_id.astype(str)
r1 = pd.read_csv(OUT / "handcheck_answers.csv", dtype={"product_id": str})
done = set(zip(r1.retailer, r1.product_id))
d = d[~d.apply(lambda r: (r.retailer, r.product_id) in done, axis=1)].reset_index(drop=True)
d["terms"] = d.matched_terms.map(lambda s: json.loads(s or "[]"))

rng = random.Random(SEED)
picked, stratum = [], {}
chg = d[d.v2_grp.notna() & (d.v2_grp != d.grp)]
by_type = {k: sorted(v.index.tolist()) for k, v in chg.groupby(chg.v2_grp + ">" + chg.grp)}
for k in by_type:
    rng.shuffle(by_type[k])
while len(picked) < N_CHANGED and any(by_type.values()):
    for k in sorted(by_type):
        if by_type[k] and len(picked) < N_CHANGED:
            i = by_type[k].pop(0)
            picked.append(i)
            stratum[i] = "changed_v2_to_v3"
for g, n in STRATA.items():
    pool = sorted(set(d.index[d.grp == g]) - set(picked))
    take = rng.sample(pool, min(n, len(pool)))
    picked += take
    stratum.update({i: g for i in take})

s = d.loc[picked].copy()
s["stratum"] = s.index.map(stratum)
s = s.sample(frac=1, random_state=SEED).reset_index(drop=True)
s["id"] = [f"R{i + 1:03d}" for i in range(len(s))]
pd.DataFrame({
    "id": s.id, "retailer": s.retailer, "url": s.url, "name": s.name, "brand": s.brand,
    "breadcrumbs": s.category_path, "ingredients": s.ingredients_text.fillna("").str.slice(0, 2000),
    "labels": s.labels.map(lambda x: "; ".join(json.loads(x or "[]"))),
    "matched_term": s.terms.map(lambda t: ", ".join(t)),
    "flags": s.terms.map(lambda t: "ambiguous_term" if set(t) & AMBIGUOUS else ""),
}).to_csv(OUT / "reval_blind.csv", index=False)
s[["id", "retailer", "product_id", "stratum", "grp", "subtype", "reason", "flags", "v2_grp"]].rename(
    columns={"grp": "classifier_group", "flags": "classifier_flags"}).to_csv(OUT / "reval_answers.csv", index=False)
(OUT / "reval_seed.txt").write_text(
    f"seed={SEED}\nstrata={json.dumps({'changed_v2_to_v3': N_CHANGED, **STRATA})}\n"
    f"drawn={json.dumps(s.stratum.value_counts().to_dict())}\n"
    f"changed_types={json.dumps((s[s.stratum == 'changed_v2_to_v3'].v2_grp + '>' + s[s.stratum == 'changed_v2_to_v3'].grp).value_counts().to_dict())}\n"
    f"excluded: all {len(done)} round-1 rows\n")
print((OUT / "reval_seed.txt").read_text(), "rows:", len(s))
