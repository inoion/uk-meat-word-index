#!/usr/bin/env bash
# Reproduce each phase. Re-runs are resumable and reuse cached raw pages (0 credits).
# Usage: ./run.sh setup|phase0|phase1|phase2|phase2b|reseg|phase3|shares|phase4sample|phase4compare|phase4adjudicated|phase4reval|phase4revalcompare|parseaudit|v4recheck|phase5|test
set -euo pipefail
cd "$(dirname "$0")"
pick_py() { if [ -x .venv/Scripts/python ]; then PY=.venv/Scripts/python; else PY=.venv/bin/python; fi; }
pick_py
export PYTHONPATH=src
SYS_PY=$(command -v python || command -v python3 || true)  # many Linux/macOS systems only have python3
case "${1:-}" in
  setup)   "${SYS_PY:?Python 3.12 not found}" -m venv .venv && pick_py && $PY -m pip install -r requirements.txt ;;
  phase0)  $PY scripts/phase0_recon.py ;;
  phase1)  $PY -m umwi.phase1 && $PY scripts/phase1_report.py ;;
  phase2)  $PY -m umwi.phase2 2 ;;                 # product pages for Phase 1 candidates
  phase2b) $PY -m umwi.phase2 2b ;;                # Tesco full catalogue (pauses on >5% failures / credit cap)
  reseg)   $PY -m umwi.phase2 reseg ;;             # re-apply segment rules to stored data, no fetching
  phase3)  $PY -m umwi.classify && $PY scripts/phase3_report.py ;;
  shares)  $PY scripts/catalogue_shares.py ;;
  phase4sample)  $PY scripts/phase4_sample.py ;;   # seeded blind sample + separate answers file
  phase4compare) $PY scripts/phase4_compare.py handcheck ;;  # round 1; needs out/handcheck_llm_labels.csv
  phase4adjudicated) $PY scripts/phase4_adjudicated.py ;;  # apply the resolved round-1 labels, score classifier
  phase4reval)   $PY scripts/phase4_revalidate_sample.py ;;  # round-2 blind sample (full ingredients)
  phase4revalcompare) $PY scripts/phase4_compare.py reval ;;  # needs out/reval_llm_labels.csv
  parseaudit) $PY scripts/phase4_parse_audit.py ;;  # v4: re-parse ingredients from data/raw, flag wrong-product text
  v4recheck) $PY scripts/phase4_v4_recheck.py ;;    # v4: score against both validated samples
  phase5)  $PY scripts/phase5_analysis.py ;;         # tables, charts, dataset + data dictionary
  test)    $PY -m unittest discover -s tests -v ;;  # synthetic strings only; needs no data or key
  *) echo "usage: $0 setup|phase0|phase1|phase2|phase2b|reseg|phase3|shares|phase4sample|phase4compare|phase4adjudicated|phase4reval|phase4revalcompare|parseaudit|v4recheck|phase5|test"; exit 1 ;;
esac
