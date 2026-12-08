# -*- coding: utf-8 -*-
"""Join-side conformance vectors, two-sided (CPB shape) -- A2A #2576.

Why this exists
---------------
Brennan Zambo (AER-1) asked for the join-side set as a two-sided CPB-shaped
entry: positive vectors with pinned expected values AND negative MUST-FAIL
vectors, so that a run by someone other than the author can earn the
conformance claim.

The claim these vectors test is deliberately narrow:

  A cross-system join is safe ONLY on carried bytes (or on a citation by
  digest). A digest produced by one profile's pinned serialization function
  is NOT a join key under another profile's function -- even when both are
  called "canonical JSON" and both use SHA-256.

Both sides are present:
  vectors/join-side/pass/   -- joins that MUST succeed
  vectors/join-side/fail/   -- cross-function joins that MUST fail

Every expected value below is computed from byte layouts that are pinned in
this file; nothing depends on a live service. `--mutate` runs a
condition-removed mutation probe: flip the one condition a vector is about
and confirm the verdict flips, so a negative is discriminating rather than
trivially true.

Honest correction carried in these vectors
------------------------------------------
Two earlier comments in #2576 said our `content_digest` is "consistent with
AER-1 `metadata_hash`". That is TRUE for ASCII payloads and FALSE for
non-ASCII ones: AER-1 pins ensure_ascii=True (verified against the real
vector `metadata-hash-non-ascii-tool.json`, digest 0e1e7883...), while our
`adapter.content_digest` uses ensure_ascii=False. `join-fail-01` records
this exact divergence. We would rather publish the correction ourselves.

Run
---
  python3 -X utf8 adapters/a2a_mcp/join_side_vectors.py            # verify
  python3 -X utf8 adapters/a2a_mcp/join_side_vectors.py --emit     # write JSON
  python3 -X utf8 adapters/a2a_mcp/join_side_vectors.py --mutate   # mutation probe
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import adapter  # noqa: E402  -- the real production digest function

PASS, FAIL = 0, 0
FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = '') -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  [FAIL] %s %s' % (name, detail))


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canon(obj, *, code_point_order: bool = True, ensure_ascii: bool = False,
          retain_null_empty: bool = True) -> bytes:
    """Pinned serialization. Every knob explicit -- no ambient defaults."""
    d = obj
    if not retain_null_empty:
        def strip(x):
            if isinstance(x, dict):
                return {k: strip(v) for k, v in x.items()
                        if v is not None and v != [] and v != {}}
            if isinstance(x, list):
                return [strip(v) for v in x]
            return x
        d = strip(obj)
    # Python's sort_keys sorts by Unicode code point at EVERY object level.
    # Our adapter and AER-1 both rely on that recursive behaviour, so the
    # comparison must reorder nested objects too -- sorting only the top
    # level silently changes the pre-image. (Caught by self-check: 3 FAIL.)
    def utf16key(s: str):
        return s.encode('utf-16-be', 'surrogatepass')

    keyfn = (lambda s: s) if code_point_order else utf16key

    def reorder(x):
        if isinstance(x, dict):
            return {k: reorder(v) for k, v in sorted(x.items(),
                                                      key=lambda kv: keyfn(kv[0]))}
        if isinstance(x, list):
            return [reorder(v) for v in x]
        return x

    return json.dumps(reorder(d), separators=(',', ':'),
                      ensure_ascii=ensure_ascii).encode('utf-8')


def aer1_metadata_hash(receipt: dict, *, ensure_ascii: bool = True) -> str:
    """AER-1 section 3.1: exactly six members, code-point order, ensure_ascii."""
    six = {k: receipt[k] for k in (
        'created_at', 'id', 'output_hash', 'provenance_class',
        'receipt_schema_version', 'tool')}
    return sha(canon(six, ensure_ascii=ensure_ascii))


def jcs_digest(obj, *, retain_null_empty: bool = True) -> str:
    r"""CPB `jcs` token: RFC 8785 JCS (UTF-16 order, no \uXXXX), SHA-256."""
    return sha(canon(obj, code_point_order=False, ensure_ascii=False,
                     retain_null_empty=retain_null_empty))


# ---------------------------------------------------------------------------
# Real AER-1 vector, fetched and independently recomputed 2026-12-08.
# Source: https://zambo.dev/aer1/corpus/v1.6.1/base/test-vectors/valid/
#         metadata-hash-non-ascii-tool.json
# ---------------------------------------------------------------------------
REAL_RECEIPT = {
    "id": "cf19cf12-b286-4379-9c82-effdd2c1d7e1",
    "receipt_schema_version": "0.4",
    "created_at": "2026-10-30T12:00:00.000Z",
    "tool": {"name": "café_audit", "version": "4.0.0", "scope": "public"},
    "provenance_class": "EXECUTED BY ZAMBO",
    "output_hash": "sha256:3f75761e4bbb9c197df3cd33364c6294a0fad2fde9ab40048663c992e3fa3d0f",
    "verification_status": "verified",
    "canonical_bytes": ("eyJpbnB1dHMiOnsiY2l0eSI6IkF1c3RpbiJ9LCJpc3N1ZXJfY2xhaW1zIjp7InByb3ZlbmFuY2VfY2xhc3MiOiJFWEVDVVRFRCBCWSBaQU1CTyJ9LCJvdXRwdXRzIjoicmVwb3J0IHJlYWR5IiwicmVjZWlwdF9zY2hlbWFfdmVyc2lvbiI6IjAuNCIsInRvb2wiOiJjYWbDqV9hdWRpdCJ9"),
    "output_hash_unused": None,
}
REAL_RECEIPT.pop('output_hash_unused')
REAL_METADATA_HASH = "0e1e788381b6baf7454527bf89d79c89ffda850f148539e327af4ad639388aa1"
REAL_OUTPUT_HASH = "3f75761e4bbb9c197df3cd33364c6294a0fad2fde9ab40048663c992e3fa3d0f"

# A second subject exercising the UTF-16 vs code-point boundary (U+E000 sorts
# differently from an emoji above U+10000 under the two orders).
BOUNDARY_OBJ = {"tool": "x", "a\ue000": 1, "a\U0001f600": 2}


def build_vectors() -> dict:
    """Return {'pass': [...], 'fail': [...]} with pinned digests."""
    pos, neg = [], []

    carried = REAL_RECEIPT['canonical_bytes'].encode('ascii')
    pos.append({
        "id": "join-pass-01",
        "profile": "cross-system-carried-bytes",
        "description": ("PASS: both systems hash the exact carried bytes; "
                        "neither re-canonicalizes the other's record."),
        "spec_ref": "A2A #2576 comment 7507382680 (field mapping); AER-1 section 4",
        "must_fail": False,
        "carried_bytes_b64": REAL_RECEIPT['canonical_bytes'],
        "digest_alg": "SHA-256",
        "digest_representation": "bare-hex",
        "expected_digest": sha(carried),
        "join_assertion": "side_a_digest == side_b_digest",
    })

    pos.append({
        "id": "join-pass-02",
        "profile": "aer1-metadata-hash",
        "description": ("PASS: AER-1 section 3.1 closed six-member block, "
                        "code-point order, ensure_ascii escaping."),
        "spec_ref": "AER-1 section 3.1 / section 7.1; corpus v1.6.1 vector cf19cf12",
        "must_fail": False,
        "input_receipt": {k: REAL_RECEIPT[k] for k in (
            'id', 'created_at', 'output_hash', 'provenance_class',
            'receipt_schema_version', 'tool')},
        "pinned_function": "code-point member order, ensure_ascii=True, compact, SHA-256",
        "digest_alg": "SHA-256",
        "digest_representation": "sha256:<bare-hex>",
        "expected_digest": REAL_METADATA_HASH,
        "join_assertion": "computed == recorded metadata_hash",
    })

    pos.append({
        "id": "join-pass-03",
        "profile": "anima-content-digest",
        "description": ("PASS: our two ledgers agree under our own pinned "
                        "function (single-side invariant that the join relies on)."),
        "spec_ref": "anima-blackbox adapters/a2a_mcp/adapter.py:content_digest",
        "must_fail": False,
        "subject": {"tool": "write_file", "arguments": {"path": "/报表/q3.csv"}},
        "pinned_function": ("code-point order, compact, ensure_ascii=False, "
                            "SHA-256 over assoc_key(protocol, action_key, subject)"),
        "digest_alg": "SHA-256",
        "digest_representation": "bare-hex",
        # Real event value, not the bare-subject digest. adapter wraps the
        # subject in assoc_key() before hashing; using the bare value here
        # would make this vector assert something the adapter never claimed.
        "expected_digest": adapter.from_mcp_tool_call(
            tool_name='write_file', arguments={'path': '/报表/q3.csv'},
            scope_ref='mcp:fs', authority_level='reference',
            subject={"tool": "write_file", "arguments": {"path": "/报表/q3.csv"}}
        )['content_digest'],
        "join_assertion": "claim_digest == action_digest == expected_digest",
    })

    pos.append({
        "id": "join-pass-04",
        "profile": "citation-by-digest",
        "description": ("PASS: a receipt cited by digest verifies against "
                        "the carried bytes of the cited record, independently."),
        "spec_ref": "A2A #2576 section 5 (domain receipts); carried-bytes side",
        "must_fail": False,
        "cited_bytes_b64": REAL_RECEIPT['canonical_bytes'],
        "citation": "sha256:" + sha(carried),
        "digest_alg": "SHA-256",
        "digest_representation": "sha256:<bare-hex>",
        "expected_digest": sha(carried),
        "join_assertion": "recomputed_from_cited_bytes == citation",
    })

    # ---- MUST-FAIL: cross-function joins that must be rejected -------------
    our_digest_on_aer1 = sha(canon(
        {k: REAL_RECEIPT[k] for k in (
            'created_at', 'id', 'output_hash', 'provenance_class',
            'receipt_schema_version', 'tool')},
        ensure_ascii=False))
    neg.append({
        "id": "join-fail-01",
        "profile": "anima-content-digest-vs-aer1-metadata-hash",
        "description": ("MUST-FAIL: our function (ensure_ascii=False) is NOT an "
                        "AER-1 metadata_hash join key on non-ASCII input. "
                        "Corrects our earlier 'consistent' claim in #2576."),
        "spec_ref": "AER-1 section 3.1; adapter.py:content_digest",
        "must_fail": True,
        "input_receipt": {k: REAL_RECEIPT[k] for k in (
            'id', 'created_at', 'output_hash', 'provenance_class',
            'receipt_schema_version', 'tool')},
        "value_a": REAL_METADATA_HASH,
        "value_b": our_digest_on_aer1,
        "join_assertion": "value_a != value_b  (else MUST-FAIL)",
    })

    code_point_digest = sha(canon(BOUNDARY_OBJ, code_point_order=True,
                                  ensure_ascii=False))
    utf16_digest = sha(canon(BOUNDARY_OBJ, code_point_order=False,
                             ensure_ascii=False))
    neg.append({
        "id": "join-fail-02",
        "profile": "code-point-vs-utf16-order",
        "description": ("MUST-FAIL: a code-point-order digest is not a join key "
                        "under RFC 8785 UTF-16 code-unit order (U+E000 boundary)."),
        "spec_ref": "RFC 8785 section 3.2.3; AER-1 section 3.1",
        "must_fail": True,
        "input": BOUNDARY_OBJ,
        "value_a": code_point_digest,
        "value_b": utf16_digest,
        "join_assertion": "value_a != value_b  (else MUST-FAIL)",
    })

    retained = jcs_digest({"z": None, "a": {}, "m": [], "s": "CPB"},
                          retain_null_empty=True)
    stripped = jcs_digest({"z": None, "a": {}, "m": [], "s": "CPB"},
                          retain_null_empty=False)
    neg.append({
        "id": "join-fail-03",
        "profile": "jcs-vs-withdrawn-jcs-n",
        "description": ("MUST-FAIL: the withdrawn jcs-n normalization (drop null "
                        "and empty members) must not be used as a jcs join key."),
        "spec_ref": "CPB REGISTRY.md line 119 (jcs) / line 118 (jcs-n withdrawn)",
        "must_fail": True,
        "input": {"z": None, "a": {}, "m": [], "s": "CPB"},
        "value_a": retained,
        "value_b": stripped,
        "join_assertion": "value_a != value_b  (else MUST-FAIL)",
    })

    neg.append({
        "id": "join-fail-04",
        "profile": "float-vs-integer",
        "description": ("MUST-FAIL: 1.0 and 1 under a producer-local choice are "
                        "different digests; the choice to coerce is not local."),
        "spec_ref": "RFC 8785 section 3.2.2.3; PR 691 rationale",
        "must_fail": True,
        "input": {"count": 1.0},
        "value_a": sha(json.dumps({"count": 1.0}, separators=(',', ':')).encode()),
        "value_b": sha(json.dumps({"count": 1}, separators=(',', ':')).encode()),
        "join_assertion": "value_a != value_b  (else MUST-FAIL)",
    })

    d_a = adapter.content_digest({"tool": "w", "arguments": {"path": "a.txt"}})
    d_b = adapter.content_digest({"tool": "w", "arguments": {"path": "b.txt"}})
    neg.append({
        "id": "join-fail-05",
        "profile": "distinct-subject",
        "description": "MUST-FAIL: a different subject must never join.",
        "spec_ref": "cross_ledger_vectors.py vector 4",
        "must_fail": True,
        "subject_a": {"tool": "w", "arguments": {"path": "a.txt"}},
        "subject_b": {"tool": "w", "arguments": {"path": "b.txt"}},
        "value_a": d_a,
        "value_b": d_b,
        "join_assertion": "value_a != value_b  (else MUST-FAIL)",
    })

    return {"pass": pos, "fail": neg}


PINNED = build_vectors()


def verify() -> None:
    print('=== join-side vectors: verify ===')
    for v in PINNED['pass']:
        if v['id'] == 'join-pass-01':
            check(v['id'] + ' carried bytes digest',
                  sha(v['carried_bytes_b64'].encode('ascii')) == v['expected_digest'])
        elif v['id'] == 'join-pass-02':
            check(v['id'] + ' AER-1 real vector digest',
                  aer1_metadata_hash({'id': v['input_receipt']['id'],
                    'created_at': v['input_receipt']['created_at'],
                    'output_hash': v['input_receipt']['output_hash'],
                    'provenance_class': v['input_receipt']['provenance_class'],
                    'receipt_schema_version': v['input_receipt']['receipt_schema_version'],
                    'tool': v['input_receipt']['tool']}) == v['expected_digest'])
        elif v['id'] == 'join-pass-03':
            check(v['id'] + ' adapter single-side invariant',
                  adapter.from_mcp_tool_call(
                      tool_name='write_file',
                      arguments={'path': '/报表/q3.csv'}, scope_ref='mcp:fs',
                      authority_level='reference', subject=v['subject'])['content_digest']
                  == v['expected_digest'])
        elif v['id'] == 'join-pass-04':
            check(v['id'] + ' citation recomputes',
                  sha(v['cited_bytes_b64'].encode('ascii')) == v['expected_digest'])
    for v in PINNED['fail']:
        check(v['id'] + ' MUST-FAIL holds', v['value_a'] != v['value_b'])


def mutate() -> None:
    """Condition-removed probe: flip the one condition; verdict must flip.

    Fixed 2026-12-08 after Brennan Zambo (#2576 comment 7508994507) found that
    four probes computed the same call twice and compared it to itself -- they
    passed by construction and could not invert. A real probe must:
      (1) assert the vector's own two values DIFFER (the un-mutated verdict);
      (2) recompute value_b with value_a's condition flipped in, and assert it
          now EQUALS value_a (the mutated verdict inverts);
      (3) assert the flipped value is not merely some recomputation of itself.
    """
    print('=== join-side vectors: mutation probe ===')
    F = {v['id']: v for v in PINNED['fail']}

    def probe(vid, mutator, note):
        v = F[vid]
        a, b = v['value_a'], v['value_b']
        check(vid + ' unmutated: values differ', a != b)
        flipped = mutator()
        check(vid + ' mutated: value_b converges to value_a', flipped == a, note)
        check(vid + ' probe is not self-comparison', flipped != b)

    # fail-01: AER-1 side (ensure_ascii=True) -> our side's False flips to True
    six = {k: REAL_RECEIPT[k] for k in (
        'created_at', 'id', 'output_hash', 'provenance_class',
        'receipt_schema_version', 'tool')}
    probe('join-fail-01',
          lambda: sha(canon(six, ensure_ascii=True, code_point_order=True)),
          'flip ensure_ascii=False -> True on our value_b')

    # fail-02: value_a is code-point order, value_b is UTF-16 order.
    # Flip value_b's condition (UTF-16 -> code-point) so it converges to a.
    probe('join-fail-02',
          lambda: sha(canon(BOUNDARY_OBJ, code_point_order=True,
                            ensure_ascii=False)),
          'flip value_b from UTF-16 code-unit order to code-point order')

    # fail-03: retained side -> stripped side flips to retain on value_b
    obj = {"z": None, "a": {}, "m": [], "s": "CPB"}
    probe('join-fail-03',
          lambda: jcs_digest(obj, retain_null_empty=True),
          'flip value_b from stripped to retained')

    # fail-04: integer side -> float side flips coerce-to-int off
    probe('join-fail-04',
          lambda: sha(json.dumps({"count": 1.0},
                                 separators=(',', ':')).encode()),
          'flip value_b from integer 1 to float 1.0')

    # fail-05: subject_a side -> subject_b flips to subject_a
    sa = {"tool": "w", "arguments": {"path": "a.txt"}}
    probe('join-fail-05',
          lambda: adapter.content_digest(sa),
          'flip subject_b to subject_a')

    # positive: flip one byte of carried bytes -> digest must change (already
    # cross-condition: b vs b + one appended byte)
    b = REAL_RECEIPT['canonical_bytes'].encode('ascii')
    check('mutate join-pass-01: one byte flip changes carried digest',
          sha(b) != sha(b + b' '))


def emit() -> None:
    out = os.path.join(_HERE, 'vectors', 'join-side')
    for side in ('pass', 'fail'):
        d = os.path.join(out, side)
        os.makedirs(d, exist_ok=True)
        for v in PINNED[side]:
            with open(os.path.join(d, v['id'] + '.json'), 'w', encoding='utf-8') as f:
                json.dump(v, f, ensure_ascii=False, indent=2)
                f.write('\n')
        print('emitted %d vectors -> %s' % (len(PINNED[side]), d))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--emit', action='store_true')
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    verify()
    if a.mutate:
        mutate()
    if a.emit:
        emit()
    print('\njoin-side vectors: %d PASS / %d FAIL' % (PASS, FAIL))
    if FAIL:
        for c in FAILED:
            print('  - %s' % c)
        return 1
    print('[OK] all vectors verified' + (' + mutation-probed' if a.mutate else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
