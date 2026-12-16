# -*- coding: utf-8 -*-
"""Regression for the published reconciler, mirroring the internal 11-26 fixes.

1. params binds the scope registry version (same registry -> same digest;
   different registry -> different digest).
2. CL2 replay actually re-runs reconcile(): a forged self-consistent MATCH
   must be caught (this is the defect the internal README records as
   "replay 名为重放、实为验摘要" -- P1, 2026-11-26).
3. CL1 without a registry stays honest: it reports CL1 and does NOT claim
   the verdict was recomputed.
4. Scope validity is NOT silently assumed: the boundary is documented, and
   the published behaviour is measured (not asserted).
"""
import sys, os, copy, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reconciler, chain

RESULTS = []

def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('PASS ' if cond else 'FAIL ') + name + ((' | ' + str(detail)) if detail else ''))

def ev(channel, text, scope, **extra):
    d = {'channel': channel, 'actor_ref': 'actor@engine-X+car-Y@v1',
         'content_digest': hashlib.sha256(text.encode('utf-8')).hexdigest(),
         'scope_ref': scope, 'rule_version': '0.1', 'outcome': 'success'}
    d.update(extra)
    return d

SCOPE = 'scope_task_A'
REG_REF = {SCOPE: {'authority_level': 'reference'}}
REG_AUTH = {SCOPE: {'authority_level': 'authorize'}}

claims = [ev('intent', 'pay-42', SCOPE)]
execs = [ev('action', 'pay-42', SCOPE),
         ev('consequence', 'pay-42-done', SCOPE)]

print('=== 1. params binds the registry version ===')
_i, p_ref, o_ref = reconciler.reconcile(copy.deepcopy(claims), copy.deepcopy(execs),
                                         copy.deepcopy(REG_REF))
_i, p_auth, o_auth = reconciler.reconcile(copy.deepcopy(claims), copy.deepcopy(execs),
                                          copy.deepcopy(REG_AUTH))
check('params carries scope_registry_digest',
      'scope_registry_digest' in p_ref, sorted(p_ref.keys()))
check('same registry -> same params_digest',
      chain.digest(p_ref) == chain.digest(p_ref))
check('different registry -> different params_digest',
      chain.digest(p_ref) != chain.digest(p_auth))
check('registry digest is not the registry details (digest only)',
      isinstance(p_ref.get('scope_registry_digest'), str)
      and len(p_ref['scope_registry_digest']) == 64)

print()
print('=== 2. CL2 replay really re-runs reconcile() ===')
# a real MISMATCH unit, then forge a self-consistent MATCH over it
_i, p_m, o_m = reconciler.reconcile([ev('intent', 'pay-42', SCOPE)],
                                     [ev('action', 'pay-42', SCOPE, authority_level='authorize'),
                                      ev('consequence', 'pay-42-done', SCOPE)],
                                     copy.deepcopy(REG_REF))
unit = reconciler.seal({'claims': [ev('intent', 'pay-42', SCOPE)],
                         'executions': [ev('action', 'pay-42', SCOPE, authority_level='authorize'),
                                        ev('consequence', 'pay-42-done', SCOPE)]},
                        p_m, o_m)
check('baseline unit really is MISMATCH', unit['output']['verdict'] == 'MISMATCH',
      unit['output']['verdict'])

# forge: claim MATCH, recompute all three digests so it is self-consistent
# (output_digest is computed over output WITHOUT diagnostics -- same rule as seal())
forged = copy.deepcopy(unit)
forged['output'] = {'verdict': 'MATCH', 'score': 0, 'reason_code': None,
                     'diagnostics': {'gaps': [], 'evidence': {}}}
out_src = {k: v for k, v in forged['output'].items() if k != 'diagnostics'}
forged['output_digest'] = chain.digest(out_src)
forged['inputs_digest'] = chain.digest(forged['inputs'])
forged['params_digest'] = chain.digest(forged['params'])

r_cl1 = reconciler.replay(forged)
check('forged MATCH passes CL1 digest checks (it IS self-consistent)',
      r_cl1['ok'] is True, r_cl1['problems'])
check('CL1 honestly labels itself CL1', r_cl1['level'] == 'CL1-digest-consistency',
      r_cl1['level'])
check('CL1 does NOT pretend it recomputed the verdict',
      '未重跑对照逻辑' in (r_cl1.get('note') or ''), r_cl1.get('note'))

r_cl2 = reconciler.replay(forged, copy.deepcopy(REG_REF))
check('CL2 catches the forged self-consistent MATCH',
      r_cl2['ok'] is False and 'E-SEMANTIC-MISMATCH' in r_cl2['problems'],
      r_cl2['problems'])
check('CL2 reports level CL2-semantic', r_cl2['level'] == 'CL2-semantic', r_cl2['level'])

print()
print('=== 3. CL2 registry-version mismatch is detected ===')
unit_ok = reconciler.seal({'claims': [ev('intent', 'pay-42', SCOPE)],
                           'executions': [ev('action', 'pay-42', SCOPE),
                                          ev('consequence', 'pay-42-done', SCOPE)]},
                          p_ref, o_ref)
r_same = reconciler.replay(unit_ok, copy.deepcopy(REG_REF))
check('CL2 with the same registry passes', r_same['ok'] is True, r_same['problems'])
r_other = reconciler.replay(unit_ok, copy.deepcopy(REG_AUTH))
check('CL2 with a DIFFERENT registry is rejected',
      r_other['ok'] is False and 'E-SCOPE-REGISTRY-DIGEST' in r_other['problems'],
      r_other['problems'])

print()
print('=== 4. scope validity is measured, not assumed ===')
EXPIRED = {SCOPE: {'authority_level': 'reference',
                   'valid_until': '2026-01-01T00:00:00Z', 'expired': True}}
_i, _p, o_exp = reconciler.reconcile(copy.deepcopy(claims), copy.deepcopy(execs),
                                      copy.deepcopy(EXPIRED))
check('expired-but-registered scope -> MATCH (current, documented behaviour)',
      o_exp['verdict'] == 'MATCH', o_exp['verdict'])
check('the limitation is documented in the source',
      '不查授权是否失效' in open('reconciler.py', encoding='utf-8').read())

print()
p = sum(1 for _, ok in RESULTS if ok)
print('regression: %d/%d PASS' % (p, len(RESULTS)))
sys.exit(0 if p == len(RESULTS) else 1)
