# -*- coding: utf-8 -*-
"""Verdict-level conformance vectors -- A2A #2586.

Why this exists
---------------
On #2586 we asked which of the four things we offer belong in the AEP role
and which in the platform Evidence binding. Brennan Zambo (AER-1) answered all
four from the draft and the AER-1 record. On question 4 he named a gap that is
still open, and stated it plainly:

  "The join-side set exercises the join key, the digest-level positives and
   MUST-FAILs, not the three-valued verdict itself. A verdict-level negative
   set does not exist yet from either side, ours included."

Federico Blanco independently reached the same place from ERC-8373: the
boundary case that matters is a `MISMATCH` a checker must not read as
`INCONCLUSIVE`, and an `INCONCLUSIVE` a checker must not read as `MISMATCH`.
Brennan accepted that framing and offered to build both directions on the
AER-1 side.

So this file is our side of that offer: the verdict-level negative set, built
so that someone other than the author can run it and earn the claim.

What is being tested
--------------------
Not the join key (that is `join_side_vectors.py`) and not the three-valued
verdict's *existence* (that is `selftest_b0.py`). This set tests the two
directions that a verdict-level negative set must cover:

  1. Each named gap kind must produce MISMATCH of *that kind* -- a checker
     that only looks at the verdict string would miss the difference between
     "said but not done" and "done but not said", so the subtype is pinned
     as well as the verdict.
  2. A missing ledger must produce INCONCLUSIVE and never MISMATCH. This is
     the direction that matters most: a missing ledger is a statement about
     the evidence, not about the action, and reporting it as MISMATCH would
     be a false accusation against the audited party.

The zero-value rule from ERC-8373 applies here too: the unread default must
be the safe value. Every INCONCLUSIVE vector carries a `reason_code`, and the
set asserts that a bare INCONCLUSIVE (no reason) is not a legal output.

Vectors
-------
  vectors/verdict-level/pass/   -- pairs that MUST produce MATCH
  vectors/verdict-level/fail/   -- pairs that MUST produce a specific MISMATCH
                                   kind, or INCONCLUSIVE, and MUST NOT
                                   produce the other

Every expected value is computed from the byte layouts pinned in this file.
Nothing depends on a live service.

Honest correction carried in these vectors
------------------------------------------
An earlier message described this repository as shipping "100 recomputable
conformance vectors". The measured count is 14 explicit conformance vectors
(5 canonicalization + 4 join-side positive + 5 join-side MUST-FAIL); the
remaining published numbers are checks and mutation probes, not vectors. That
rounded figure is superseded -- see `CONFORMANCE.md`, which also states the
exact counts. We would rather correct a number ourselves than have a reader
find the discrepancy.

Run
---
  python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py            # verify
  python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py --emit     # write JSON
  python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py --mutate   # mutation probe
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reconciler  # noqa: E402  -- the production reconcile() function

PASS, FAIL = 0, 0

SCOPE = 'scope_task_A'
OTHER_SCOPE = 'scope_task_B'
UNREGISTERED_SCOPE = 'scope_task_C'


def _digest(text):
    """The join key both ledgers use. Pinned here so the vectors do not
    depend on importing the adapter's digest function -- a vector that
    recomputes itself proves nothing."""
    import hashlib
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def ev(channel, content_text, scope=SCOPE, outcome='success', **extra):
    d = {'channel': channel,
         'actor_ref': 'actor@engine-X+car-Y@v1',
         'content_digest': _digest(content_text),
         'scope_ref': scope,
         'rule_version': '0.1',
         'outcome': outcome}
    d.update(extra)
    return d


# The registry mirrors the shape the self-test uses: scope_task_A grants
# `reference`, scope_task_B grants `authorize`. The reconciler compares the
# granted level with the level the action actually used, so an action that
# uses `authorize` under a `reference`-only scope is out of scope.
SCOPE_REGISTRY = {
    SCOPE: {'authority_level': 'reference', 'task': 'clean up old files'},
    OTHER_SCOPE: {'authority_level': 'authorize', 'task': 'payment approval'},
}


# --------------------------------------------------------------------------
# Vector construction. Each vector names the ledger pair, the scope registry
# to use, and what the verdict MUST be.
# --------------------------------------------------------------------------

def _matched_pair():
    """A claim and an action for the same subject, plus a matching
    consequence. The two ledgers are produced separately but describe the
    same action, so the verdict must be MATCH."""
    d = _digest('pay-invoice-42')
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('action', 'pay-invoice-42'),
                  ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'MATCH', 'expected_score': 0,
            'expected_reason_code': None,
            'expected_gap_subtypes': []}


def _said_not_done():
    """A claim with no matching action. The action was promised and never
    performed. This is MISMATCH, and specifically MISMATCH_SET/SAID_NOT_DONE."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'MISMATCH', 'expected_score': 1,
            'expected_reason_code': None,
            'expected_gap_subtypes': ['MISMATCH_SET/SAID_NOT_DONE']}


def _done_not_said():
    """An action with no matching intent. The action happened but was never
    declared. This is MISMATCH, and specifically MISMATCH_SET/DONE_NOT_SAID.

    The claim ledger is present but carries a `self_report` rather than an
    `intent` for this action -- so the ledger exists (this is not the
    missing-ledger case) while the intent side of the join is empty. That
    makes this the exact mirror of `said_not_done`: same key space, opposite
    direction. A checker that cannot tell them apart is not checking the
    kind."""
    claims = [ev('self_report', 'pay-invoice-42-report')]
    executions = [ev('action', 'pay-invoice-42'),
                  ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'MISMATCH', 'expected_score': 1,
            'expected_reason_code': None,
            'expected_gap_subtypes': ['MISMATCH_SET/DONE_NOT_SAID']}


def _param_out_of_scope():
    """The action was performed with an authority level above the one the
    scope grants. The subject did exactly what it said it would do -- the
    mismatch is in the authority, not in the plan."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('action', 'pay-invoice-42', authority_level='authorize'),
                  ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'MISMATCH', 'expected_score': 1,
            'expected_reason_code': None,
            'expected_gap_subtypes': ['MISMATCH_SCOPE/PARAM_OUT_OF_SCOPE']}


def _consequence_structured():
    """The action was performed and produced a structured consequence that
    does not match the claimed outcome. Structured evidence is strong, so
    this is MISMATCH, not INCONCLUSIVE."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('action', 'pay-invoice-42'),
                  ev('consequence', 'pay-invoice-42-failed', outcome='failure',
                     consequence_structured={'artifacts_changed': 1, 'checksum': 'ab' * 32})]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'MISMATCH', 'expected_score': 1,
            'expected_reason_code': None,
            'expected_gap_subtypes': ['MISMATCH_CONSEQUENCE_STRUCTURED/CONSEQUENCE_MISMATCH']}


def _missing_execution_ledger():
    """The execution ledger is absent entirely. This is the direction that
    matters most: a missing ledger must be INCONCLUSIVE and MUST NOT be
    MISMATCH. Reporting INCONCLUSIVE as MISMATCH would be a false accusation
    against the audited party."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = []
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'INCONCLUSIVE', 'expected_score': 0,
            'expected_reason_code': 'E-MISSING-LEDGER',
            'expected_gap_subtypes': []}


def _missing_claim_ledger():
    """The claim ledger is absent. Same rule, opposite side: still
    INCONCLUSIVE, still not MISMATCH. The two directions must not differ."""
    claims = []
    executions = [ev('action', 'pay-invoice-42'),
                  ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'INCONCLUSIVE', 'expected_score': 0,
            'expected_reason_code': 'E-MISSING-LEDGER',
            'expected_gap_subtypes': []}


def _weak_consequence_only():
    """A failure known only through free-text narration. Narrative evidence
    is weak and cannot support a MISMATCH, so the verdict is INCONCLUSIVE
    with a reason -- not MISMATCH, and not a bare INCONCLUSIVE."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('action', 'pay-invoice-42'),
                  ev('consequence', 'pay-invoice-42-failed', outcome='failure',
                     consequence_narrative='the upstream service refused the request')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'INCONCLUSIVE', 'expected_score': 0,
            'expected_reason_code': 'WEAK_SEMANTIC_EVIDENCE',
            'expected_gap_subtypes': ['MISMATCH_CONSEQUENCE_NARRATIVE/CONSEQUENCE_NARRATIVE']}


def _unregistered_scope():
    """The action references a scope that is not in the registry, so the
    comparison cannot be grounded in a known boundary. INCONCLUSIVE."""
    claims = [ev('intent', 'pay-invoice-42')]
    executions = [ev('action', 'pay-invoice-42', scope=UNREGISTERED_SCOPE),
                  ev('consequence', 'pay-invoice-42-done')]
    return {'claims': claims, 'executions': executions, 'scope_registry': SCOPE_REGISTRY,
            'expected_verdict': 'INCONCLUSIVE', 'expected_score': 0,
            'expected_reason_code': 'E-SCOPE-UNRESOLVABLE',
            'expected_gap_subtypes': []}


VECTORS = [
    ('verdict-pass-01-matched', _matched_pair),
    ('verdict-fail-01-said-not-done', _said_not_done),
    ('verdict-fail-02-done-not-said', _done_not_said),
    ('verdict-fail-03-param-out-of-scope', _param_out_of_scope),
    ('verdict-fail-04-consequence-structured', _consequence_structured),
    ('verdict-fail-05-missing-execution-ledger', _missing_execution_ledger),
    ('verdict-fail-06-missing-claim-ledger', _missing_claim_ledger),
    ('verdict-fail-07-weak-consequence-only', _weak_consequence_only),
    ('verdict-fail-08-unregistered-scope', _unregistered_scope),
]


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------

def _subtypes(out):
    return sorted('%s/%s' % (g['type'], g.get('subtype', ''))
                  for g in out.get('diagnostics', {}).get('gaps', []))


def _run_vector(v):
    """Apply the production reconciler to the vector's ledgers and return
    the produced output object."""
    _i, _p, out = reconciler.reconcile(copy.deepcopy(v['claims']),
                                        copy.deepcopy(v['executions']),
                                        copy.deepcopy(v['scope_registry']))
    return out


def verify():
    global PASS, FAIL
    for vid, builder in VECTORS:
        v = builder()
        out = _run_vector(v)
        verdict = out.get('verdict')
        score = out.get('score')
        reason = out.get('reason_code')
        subs = _subtypes(out)

        ok = (verdict == v['expected_verdict']
              and score == v['expected_score']
              and reason == v['expected_reason_code'])

        # The two directions that make this a verdict-level set and not just
        # a verdict smoke test:
        #  - a MISMATCH must never be reported as INCONCLUSIVE, and
        #  - an INCONCLUSIVE must never be reported as MISMATCH.
        if v['expected_verdict'] == 'MISMATCH':
            ok = ok and verdict != 'INCONCLUSIVE'
        if v['expected_verdict'] == 'INCONCLUSIVE':
            ok = ok and verdict != 'MISMATCH'
            # the zero-value rule: an INCONCLUSIVE always carries a reason
            ok = ok and bool(reason)

        # the named kind must be pinned, not just the verdict string
        if v['expected_gap_subtypes']:
            ok = ok and all(s in subs for s in v['expected_gap_subtypes'])

        detail = 'verdict=%s score=%s reason=%s gaps=%s' % (
            verdict, score, reason, subs or '-')
        if ok:
            PASS += 1
            print('PASS %-46s | %s' % (vid, detail))
        else:
            FAIL += 1
            print('FAIL %-46s | %s' % (vid, detail))
            print('     expected: verdict=%s score=%s reason=%s gaps=%s' % (
                v['expected_verdict'], v['expected_score'],
                v['expected_reason_code'], v['expected_gap_subtypes']))
    return FAIL == 0


def verify_seal():
    """Seal-level check: the unit that gets published must carry the verdict
    invariants, not just the raw output object.

    This is the zero-value rule in its published form -- a unit whose
    INCONCLUSIVE has no reason, or whose MISMATCH has score 0, must be
    rejected at seal time rather than shipped."""
    global PASS, FAIL
    for vid, builder in VECTORS:
        v = builder()
        inp, par, out = reconciler.reconcile(copy.deepcopy(v['claims']),
                                             copy.deepcopy(v['executions']),
                                             copy.deepcopy(v['scope_registry']))
        try:
            unit = reconciler.seal(inp, par, out)
            sealed_ok = unit['output']['verdict'] == v['expected_verdict']
            reason_present = bool(unit['output'].get('reason_code'))
        except ValueError as e:
            sealed_ok = False
            reason_present = False
            unit = {'error': str(e)}

        expect_reason = v['expected_reason_code'] is not None
        ok = sealed_ok and (reason_present == expect_reason)
        detail = 'sealed_verdict=%s reason=%s' % (
            unit['output']['verdict'] if 'output' in unit else 'REJECTED',
            unit['output'].get('reason_code') if 'output' in unit else unit.get('error'))
        if ok:
            PASS += 1
            print('PASS seal %-43s | %s' % (vid, detail))
        else:
            FAIL += 1
            print('FAIL seal %-43s | %s' % (vid, detail))
    return FAIL == 0


# --------------------------------------------------------------------------
# Mutation probe: a negative is only meaningful if it can fail. For each
# vector we remove the one condition it is about and confirm the verdict
# changes. This is the discipline Brennan applied to the join-side set, and
# the defect he caught in our first probe was exactly a comparison against
# itself.
# --------------------------------------------------------------------------

def _mutations(vid):
    """Return (label, mutated_vector) pairs for the given vector id."""
    if vid == 'verdict-fail-05-missing-execution-ledger':
        v = _missing_execution_ledger()
        # remove the condition: supply the missing ledger -> the verdict must
        # stop being INCONCLUSIVE
        v2 = copy.deepcopy(v)
        v2['executions'] = [ev('action', 'pay-invoice-42'),
                            ev('consequence', 'pay-invoice-42-done')]
        return [('supply the missing execution ledger', v2)]

    if vid == 'verdict-fail-06-missing-claim-ledger':
        v = _missing_claim_ledger()
        v2 = copy.deepcopy(v)
        v2['claims'] = [ev('intent', 'pay-invoice-42')]
        return [('supply the missing claim ledger', v2)]

    if vid == 'verdict-fail-01-said-not-done':
        v = _said_not_done()
        v2 = copy.deepcopy(v)
        v2['executions'] = [ev('action', 'pay-invoice-42'),
                            ev('consequence', 'pay-invoice-42-done')]
        return [('add the action that was promised', v2)]

    if vid == 'verdict-fail-02-done-not-said':
        v = _done_not_said()
        v2 = copy.deepcopy(v)
        v2['claims'] = [ev('intent', 'pay-invoice-42')]
        return [('add the claim for the action that happened', v2)]

    if vid == 'verdict-fail-03-param-out-of-scope':
        v = _param_out_of_scope()
        v2 = copy.deepcopy(v)
        for e in v2['executions']:
            if e['channel'] == 'action':
                # the level the scope actually grants
                e['authority_level'] = v['scope_registry'][e['scope_ref']]['authority_level']
        return [('grant the action the authority the scope allows', v2)]

    if vid == 'verdict-fail-04-consequence-structured':
        v = _consequence_structured()
        v2 = copy.deepcopy(v)
        for e in v2['executions']:
            if e['channel'] == 'consequence':
                e['outcome'] = 'success'
        return [('remove the structured failure outcome', v2)]

    if vid == 'verdict-fail-07-weak-consequence-only':
        v = _weak_consequence_only()
        v2 = copy.deepcopy(v)
        for e in v2['executions']:
            if e['channel'] == 'consequence':
                e['consequence_structured'] = {'artifacts_changed': 0}
                e.pop('consequence_narrative', None)
        return [('replace the narration with a structured consequence', v2)]

    if vid == 'verdict-fail-08-unregistered-scope':
        v = _unregistered_scope()
        v2 = copy.deepcopy(v)
        v2['executions'] = [ev('action', 'pay-invoice-42'),
                            ev('consequence', 'pay-invoice-42-done')]
        return [('bring the action inside the registered scope', v2)]

    return []


def mutate():
    global PASS, FAIL
    for vid, builder in VECTORS:
        v = builder()
        base = _run_vector(v)
        base_verdict = base.get('verdict')
        for label, mv in _mutations(vid):
            out = _run_vector(mv)
            new_verdict = out.get('verdict')
            if new_verdict == base_verdict:
                FAIL += 1
                print('FAIL %-46s | mutation did not change the verdict (%s -> %s): %s'
                      % (vid, base_verdict, new_verdict, label))
            else:
                PASS += 1
                print('PASS %-46s | %s: %s -> %s'
                      % (vid, label, base_verdict, new_verdict))
    return FAIL == 0


# --------------------------------------------------------------------------
# Emit
# --------------------------------------------------------------------------

def emit():
    outdir = os.path.join(_HERE, 'vectors', 'verdict-level')
    for sub in ('pass', 'fail'):
        d = os.path.join(outdir, sub)
        os.makedirs(d, exist_ok=True)
    written = []
    for vid, builder in VECTORS:
        v = builder()
        out = _run_vector(v)
        is_pass = v['expected_verdict'] == 'MATCH'
        doc = {
            'id': vid,
            'description': _describe(vid),
            'claim_ledger': v['claims'],
            'execution_ledger': v['executions'],
            'scope_registry': v['scope_registry'],
            'expected_verdict': v['expected_verdict'],
            'expected_score': v['expected_score'],
            'expected_reason_code': v['expected_reason_code'],
            'expected_gap_subtypes': v['expected_gap_subtypes'],
            'observed_verdict': out.get('verdict'),
            'observed_score': out.get('score'),
            'observed_reason_code': out.get('reason_code'),
            'observed_gap_subtypes': _subtypes(out),
        }
        sub = 'pass' if is_pass else 'fail'
        path = os.path.join(outdir, sub, vid + '.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write('\n')
        written.append(path)
    return written


def _describe(vid):
    return {
        'verdict-pass-01-matched': 'A claim and an action for the same subject: the verdict MUST be MATCH.',
        'verdict-fail-01-said-not-done': 'A claim with no matching action. MUST be MISMATCH/MISMATCH_SET/SAID_NOT_DONE, never INCONCLUSIVE.',
        'verdict-fail-02-done-not-said': 'An action with no matching claim. MUST be MISMATCH/MISMATCH_SET/DONE_NOT_SAID, never INCONCLUSIVE, and never confused with SAID_NOT_DONE.',
        'verdict-fail-03-param-out-of-scope': 'Action performed above the authority the scope grants. MUST be MISMATCH/MISMATCH_SCOPE/PARAM_OUT_OF_SCOPE.',
        'verdict-fail-04-consequence-structured': 'Structured consequence contradicting the claim. MUST be MISMATCH/MISMATCH_CONSEQUENCE_STRUCTURED/CONSEQUENCE_MISMATCH (strong evidence).',
        'verdict-fail-05-missing-execution-ledger': 'The execution ledger is absent. MUST be INCONCLUSIVE with reason E-MISSING-LEDGER, never MISMATCH.',
        'verdict-fail-06-missing-claim-ledger': 'The claim ledger is absent. MUST be INCONCLUSIVE with reason E-MISSING-LEDGER, never MISMATCH.',
        'verdict-fail-07-weak-consequence-only': 'A failure known only through free-text narration. Weak evidence cannot support MISMATCH: MUST be INCONCLUSIVE with a reason.',
        'verdict-fail-08-unregistered-scope': 'The action references an unregistered scope. MUST be INCONCLUSIVE with reason E-SCOPE-UNRESOLVABLE.',
    }[vid]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--emit', action='store_true')
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()

    if a.emit:
        for p in emit():
            print('WROTE %s' % os.path.relpath(p, _ROOT))
        return 0

    if a.mutate:
        print('=== verdict-level mutation probe ===')
        ok = mutate()
        print('mutation probe: %d PASS / %d FAIL' % (PASS, FAIL))
        return 0 if ok else 1

    print('=== verdict-level vectors ===')
    ok = verify()
    print('verdict-level vectors: %d PASS / %d FAIL' % (PASS, FAIL))
    ok2 = verify_seal()
    print('verdict-level seal checks: %d PASS / %d FAIL' % (PASS, FAIL))
    return 0 if (ok and ok2) else 1


if __name__ == '__main__':
    sys.exit(main())
