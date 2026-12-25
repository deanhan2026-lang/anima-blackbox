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
| Verdict-level vectors (`vectors/verdict-level/`) | 9 | `ls adapters/a2a_mcp/vectors/verdict-level/*/*.json \| wc -l` |
| Explicit conformance vectors total | **23** | 5 + 4 + 5 + 9 |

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
| Verdict-level vectors | 9/9 PASS | `python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py` |
| Verdict-level seal checks | 9/9 PASS | (same command, second section) |
| Registry-version binding + two-level replay | 14/14 PASS | `python3 -X utf8 test_registry_binding.py` |
| Judge integrity + pass^k acceptance | 27/27 PASS | `python3 -X utf8 test_judge_integrity.py` |
| Published-claim verification gate | 13/13 PASS | `python3 -X utf8 adapters/a2a_mcp/verify_claims.py` |
| Release-package integrity | 57/57 OK | `sha256sum -c MANIFEST.sha256` |
| Negative-condition probes (join-side) | 5 | `python3 -X utf8 adapters/a2a_mcp/join_side_vectors.py` |
| Negative-condition probes (verdict-level) | 8/8 | `python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py --mutate` |

## The two negative directions, and why they are the hard ones

The verdict-level set exists because the join-key set cannot cover it. Brennan's
question on the A2A AUDIT-slot issue was whether a `MISMATCH` needs a negative vector
at the slot level, and his answer was that no verdict-level negative set existed on
either side yet. These are the two directions it has to cover:

- a `MISMATCH` that a checker must not read as `INCONCLUSIVE` — each named gap kind
  must produce MISMATCH *of that kind*, with the subtype pinned;
- an `INCONCLUSIVE` that a checker must not read as `MISMATCH` — a missing ledger is a
  statement about the evidence, and reporting it as MISMATCH would be a false
  accusation against the audited party.

Every INCONCLUSIVE vector carries a `reason_code`; a bare INCONCLUSIVE is not a legal
sealed output. This is the same zero-value rule that ERC-8373 applies to `unverifiable`:
the unread default must be the safe value, never a silent yes.

## Rule for external statements

Use **"23 explicit conformance vectors (5 canonicalization + 4 positive join-side + 5
MUST-FAIL join-side + 9 verdict-level), plus the separately published negative probes and
self-tests"**. Do not use a single combined number, and do not round. The counts above are
the authoritative surface as of 2026-12-16; if vectors are added, update this file and the
manifest together.

## Boundary

Vector counts and passing self-tests are evidence that the checkable parts of this
reference implementation behave as described. They are not evidence of production
readiness, of complete behavioral coverage, or of any external party's independent
verification. See the README boundary section.

One boundary is worth naming here because it is easy to assume away: **the reconciler
does not adjudicate authorization validity.** The scope-resolvability gate checks registry
membership only — it does not read `valid_until` / `expired` / `revoked` fields. A scope
that has expired but is still registered still participates in the comparison and may
produce `MATCH`. This is measured, not assumed: `test_registry_binding.py` asserts the
current behaviour and asserts that the limitation is documented in the source. The
reconciler answers "do the two ledgers describe the same thing"; it does not answer "was
the authorization still valid at the time". That question belongs to the registry holder's
semantics and is not performed here.

The published `replay()` therefore has two honest levels: `CL1-digest-consistency`
without a registry (proves "not tampered with", not that the verdict is right) and
`CL2-semantic` with the same-version registry (actually re-runs the reconciliation). The
unit carries `params.scope_registry_digest`, so substituting a different registry version
changes the digest and is detected (`E-SCOPE-REGISTRY-DIGEST`).
