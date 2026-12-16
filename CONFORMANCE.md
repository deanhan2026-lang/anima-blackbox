# Conformance surface — exact, reproducible counts

> Purpose: replace any remembered or rounded figure with a count a reader can rerun.
> If a number appears in a talk, paper, or mailing-list post, cite this file, not memory.

## Why this file exists

An earlier mailing-list message described this repository as shipping "100 recomputable
conformance vectors". That figure was a rounded impression, not a measured count. It is
superseded by the numbers below, which are derived from the files in this repository and
can be recomputed with the commands given. We would rather correct a number ourselves than
have a reader find the discrepancy.

## What is actually in the repository

| Surface | Count | How to reproduce |
|---|---|---|
| Canonicalization vectors (`canon_vectors.json`) | 5 | `python3 -c "import json;print(len(json.load(open('canon_vectors.json'))['vectors']))"` |
| Join-side positive vectors | 4 | `ls adapters/a2a_mcp/vectors/join-side/pass/*.json \| wc -l` |
| Join-side MUST-FAIL vectors | 5 | `ls adapters/a2a_mcp/vectors/join-side/fail/*.json \| wc -l` |
| Explicit conformance vectors total | **14** | 5 + 4 + 5 |

## Separate from vectors: checks and negative probes

These are tests and mutation probes, not vectors. They are listed so the two categories
cannot be added together by accident.

| Surface | Result | Command |
|---|---|---|
| B0 self-test | 24/24 PASS | `python3 -X utf8 selftest_b0.py` |
| Canonicalization self-test | ALL PASS | `python3 -X utf8 canon_vectors.py` |
| Chain segmented self-test | 5/5 PASS | `python3 -X utf8 chain.py` |
| Cross-ledger association vectors | 11 PASS / 0 FAIL | `python3 -X utf8 adapters/a2a_mcp/cross_ledger_vectors.py` |
| Adapter self-test | 40 PASS / 0 FAIL | `python3 -X utf8 adapters/a2a_mcp/selftest.py` |
| MVP runner self-test | 14/14 PASS | `python3 -X utf8 mvp_runner.py --self-test` |
| Published-claim verification gate | 10/10 PASS | `python3 -X utf8 adapters/a2a_mcp/verify_claims.py` |
| Release-package integrity | 40/40 OK | `sha256sum -c MANIFEST.sha256` |
| Negative-condition probes (join-side) | 5 | `python3 -X utf8 adapters/a2a_mcp/join_side_vectors.py` |

## Rule for external statements

Use **"14 explicit conformance vectors (5 canonicalization + 4 positive join-side + 5
MUST-FAIL join-side), plus the separately published negative probes and self-tests"**.
Do not use a single combined number. The counts above are the authoritative surface as of
2026-12-16; if vectors are added, update this file and the count gate together.

## Boundary

Vector counts and passing self-tests are evidence that the checkable parts of this
reference implementation behave as described. They are not evidence of production
readiness, of complete behavioral coverage, or of any external party's independent
verification. See the README boundary section.
