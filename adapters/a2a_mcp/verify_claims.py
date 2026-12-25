# -*- coding: utf-8 -*-
"""对外宣称能力核验 · 每条主张必须实测通过才允许写进对外材料

用法：python3 -X utf8 adapters/a2a_mcp/verify_claims.py

这是纪律闸门：任何要写进 BoF 邮件 / A2A 评论 / README 的能力主张，
都必须在这里有对应的 PASS。跑不过 = 不能说。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
for p in (_ROOT, _HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import adapter  # noqa: E402

RESULTS = []


def claim(name, fn):
    """跑一条对外宣称的能力主张，PASS 才允许引用。"""
    try:
        ok, detail = fn()
    except Exception as e:  # noqa: BLE001
        ok, detail = False, 'EXC: %s: %s' % (type(e).__name__, e)
    RESULTS.append((name, ok, detail))
    print('  [%s] %s%s' % ('PASS' if ok else 'FAIL', name,
                           ('  -> %s' % detail) if detail else ''))
    return ok


def _ledger_set():
    from ledgers import LedgerSet
    tmp = tempfile.mkdtemp(prefix='bb_claim_')
    # scope_ref 必须已在授权边界注册表里（账本只引用不创建）
    return tmp, LedgerSet(tmp, scope_registry={'mcp:fs': {'authority_level': 'reference'}})


def _ev(**kw):
    """构造一条符合账本字段契约的事件。

    必填：channel / occurred_at / actor_ref / content / scope_ref /
          rule_version / outcome
    """
    base = {
        'channel': 'intent',
        'occurred_at': '2026-12-07T00:00:00Z',
        'actor_ref': 'agent-demo',
        'content': {'action': 'write_file', 'path': 'a.txt'},
        'scope_ref': 'mcp:fs',
        'rule_version': '0.1',
        'outcome': 'success',
    }
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
print('=== 对外宣称能力核验 ===\n')

def c1():
    """宣称：两账写入分离，A 账写入者不能写 B 账。"""
    from ledgers import PermError, A_WRITER
    tmp, ls = _ledger_set()
    try:
        ls.write_claim(_ev(channel='intent'), '2026-12-07T00:00:00Z')
        try:
            ls.write_execution(_ev(channel='action'), '2026-12-07T00:00:00Z',
                               writer_token=A_WRITER)
            return False, '跨账写入未被拒'
        except PermError as e:
            return True, str(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def c2():
    """宣称：第三方可从两账字节独立重放出判定。"""
    tmp = tempfile.mkdtemp(prefix='bb_claim_')
    try:
        scope = {'mcp:fs': {'authority_level': 'reference'}}
        s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
        s2 = {'tool': 'write_file', 'arguments': {'path': 'b.txt'}}
        adapter.append_claim(tmp, adapter.from_mcp_tool_call(
            tool_name='write_file', arguments={'path': 'a.txt'}, scope_ref='mcp:fs',
            authority_level='reference', subject=s1))
        adapter.append_claim(tmp, adapter.from_mcp_tool_call(
            tool_name='write_file', arguments={'path': 'b.txt'}, scope_ref='mcp:fs',
            authority_level='reference', subject=s2))
        adapter.append_action(tmp, adapter.from_mcp_tool_result(
            tool_name='write_file', result={'path': 'a.txt'}, scope_ref='mcp:fs',
            authority_level='reference', subject=s1))
        _, _, out = adapter.verdict_now(tmp, scope)
        gaps = out.get('diagnostics', {}).get('gaps', [])
        ok = (out['verdict'] == 'MISMATCH' and out['score'] == 1 and
              any(g.get('subtype') == 'SAID_NOT_DONE' for g in gaps))
        return ok, 'verdict=%s score=%s' % (out['verdict'], out['score'])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def c3():
    """宣称：缺失账判 INCONCLUSIVE，不伪装成 MISMATCH。"""
    tmp = tempfile.mkdtemp(prefix='bb_claim_')
    try:
        _, _, out = adapter.verdict_now(tmp, {'mcp:fs': {'authority_level': 'reference'}})
        ok = out['verdict'] == 'INCONCLUSIVE' and out.get('reason_code') == 'E-MISSING-LEDGER'
        return ok, 'verdict=%s reason=%s' % (out['verdict'], out.get('reason_code'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def c4():
    """宣称：单边账（只写 A 账）也判 INCONCLUSIVE。"""
    tmp = tempfile.mkdtemp(prefix='bb_claim_')
    try:
        s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
        adapter.append_claim(tmp, adapter.from_mcp_tool_call(
            tool_name='write_file', arguments={'path': 'a.txt'}, scope_ref='mcp:fs',
            authority_level='reference', subject=s1))
        _, _, out = adapter.verdict_now(tmp, {'mcp:fs': {'authority_level': 'reference'}})
        ok = out['verdict'] == 'INCONCLUSIVE'
        return ok, 'verdict=%s' % out['verdict']
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def c5():
    """宣称：参数越界（reference 被提权为 authorize）必须检出。"""
    tmp = tempfile.mkdtemp(prefix='bb_claim_')
    try:
        scope = {'mcp:fs': {'authority_level': 'reference'}}
        s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
        adapter.append_claim(tmp, adapter.from_mcp_tool_call(
            tool_name='write_file', arguments={'path': 'a.txt'}, scope_ref='mcp:fs',
            authority_level='reference', subject=s1))
        adapter.append_action(tmp, adapter.from_mcp_tool_result(
            tool_name='write_file', result={'path': 'a.txt'}, scope_ref='mcp:fs',
            authority_level='authorize', subject=s1))
        _, _, out = adapter.verdict_now(tmp, scope)
        gaps = out.get('diagnostics', {}).get('gaps', [])
        ok = any(g.get('subtype') == 'PARAM_OUT_OF_SCOPE' for g in gaps)
        return ok, 'verdict=%s gaps=%s' % (out['verdict'],
                                           [g.get('subtype') for g in gaps])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def c6():
    """宣称：适配器不改协议消息结构，只吃已解出的字段。"""
    src = open(os.path.join(_HERE, 'adapter.py'), encoding='utf-8').read()
    banned = ['import a2a', 'from a2a', 'import mcp', 'from mcp',
              'requests', 'httpx', 'urllib.request', 'socket']
    hit = [b for b in banned if b in src]
    return (not hit), ('命中: %s' % hit) if hit else '无协议/网络依赖'


def c7():
    """宣称：参数与 A2A parts 只留摘要，原文不落盘。"""
    import json as _json
    msg = {'parts': [{'kind': 'text', 'text': 'SECRET-PAYLOAD-STRING'}]}
    ev = adapter.from_a2a_message(skill='s', message=msg, scope_ref='a2a:x')
    blob = _json.dumps(ev, ensure_ascii=False)
    ok = 'SECRET-PAYLOAD-STRING' not in blob
    return ok, ('原文未出现' if ok else '原文泄漏')


def c8():
    """宣称：自测规模与全部通过。"""
    import subprocess
    r = subprocess.run([sys.executable, '-X', 'utf8',
                        os.path.join(_HERE, 'selftest.py')],
                       capture_output=True, text=True, encoding='utf-8')
    tail = [l for l in (r.stdout or '').splitlines() if 'PASS /' in l]
    ok = r.returncode == 0 and tail
    return bool(ok), tail[-1].strip() if tail else 'no summary'


def c9():
    """宣称：边界诚实 —— 实现是进程级隔离，非 OS 账号级。"""
    from ledgers import LedgerSet
    import inspect as _inspect
    src = _inspect.getsource(LedgerSet)
    # 确认隔离靠进程内 token 判断，不是 os.chmod / 文件权限
    uses_os_perm = any(k in src for k in ['chmod', 'os.access', 'ACL', 'uid', 'setuid'])
    ok = (not uses_os_perm)
    return ok, ('确认为进程内 token 校验，未使用 OS 权限机制'
                if ok else '意外：出现 OS 权限机制 %s' % uses_os_perm)


def c10():
    """宣称：跨账关联不受两侧序列化差异影响（关联摘要单一口径）。"""
    import subprocess
    r = subprocess.run([sys.executable, '-X', 'utf8',
                        os.path.join(_HERE, 'cross_ledger_vectors.py')],
                       capture_output=True, text=True, encoding='utf-8')
    tail = [l for l in (r.stdout or '').splitlines() if 'PASS /' in l]
    return (r.returncode == 0 and tail), (tail[-1].strip() if tail else 'no summary')


def c11():
    """宣称：判定单元绑定授权边界注册表版本——换版即换摘要，外部可检出。

    这条主张针对 2026-12-16 修掉的真缺陷：旧版 params 不含注册表摘要，
    同一组事件在两版注册表下 verdict 不同却带同一个 params_digest。
    """
    import copy
    import hashlib
    import chain
    import reconciler

    scope = 'scope_task_A'
    reg_ref = {scope: {'authority_level': 'reference'}}
    reg_auth = {scope: {'authority_level': 'authorize'}}

    def ev(ch, text, **extra):
        d = {'channel': ch, 'actor_ref': 'actor@engine-X+car-Y@v1',
             'content_digest': hashlib.sha256(text.encode('utf-8')).hexdigest(),
             'scope_ref': scope, 'rule_version': '0.1', 'outcome': 'success'}
        d.update(extra)
        return d

    claims = [ev('intent', 'pay-42')]
    execs = [ev('action', 'pay-42', authority_level='authorize'),
             ev('consequence', 'pay-42-done')]
    _i, p_ref, o_ref = reconciler.reconcile(copy.deepcopy(claims), copy.deepcopy(execs),
                                             copy.deepcopy(reg_ref))
    _i, p_auth, o_auth = reconciler.reconcile(copy.deepcopy(claims), copy.deepcopy(execs),
                                               copy.deepcopy(reg_auth))
    ok = (
        'scope_registry_digest' in p_ref
        and len(p_ref.get('scope_registry_digest') or '') == 64
        and chain.digest(p_ref) != chain.digest(p_auth)
        and o_ref['verdict'] != o_auth['verdict']
    )
    return ok, ('verdict %s vs %s；params_digest 随注册表版本变化' % (
        o_ref['verdict'], o_auth['verdict'])) if ok else '注册表版本未绑定，换版摘要不变'


def c12():
    """宣称：CL2-semantic 真重放——伪造的三摘要自洽 MATCH 必须被检出。

    这条主张针对 2026-12-16 修掉的真缺陷：旧版 replay() 只回显 verdict，
    从未调用 reconcile()，伪造自洽 MATCH 会通过。
    """
    import copy
    import hashlib
    import chain
    import reconciler

    scope = 'scope_task_A'
    reg = {scope: {'authority_level': 'reference'}}

    def ev(ch, text, **extra):
        d = {'channel': ch, 'actor_ref': 'actor@engine-X+car-Y@v1',
             'content_digest': hashlib.sha256(text.encode('utf-8')).hexdigest(),
             'scope_ref': scope, 'rule_version': '0.1', 'outcome': 'success'}
        d.update(extra)
        return d

    claims = [ev('intent', 'pay-42')]
    execs = [ev('action', 'pay-42', authority_level='authorize'),
             ev('consequence', 'pay-42-done')]
    _i, par, out = reconciler.reconcile(claims, execs, reg)
    unit = reconciler.seal({'claims': claims, 'executions': execs}, par, out)

    forged = copy.deepcopy(unit)
    forged['output'] = {'verdict': 'MATCH', 'score': 0, 'reason_code': None,
                         'diagnostics': {}}
    out_src = {k: v for k, v in forged['output'].items() if k != 'diagnostics'}
    forged['output_digest'] = chain.digest(out_src)
    forged['inputs_digest'] = chain.digest(forged['inputs'])
    forged['params_digest'] = chain.digest(forged['params'])

    cl1 = reconciler.replay(forged)
    cl2 = reconciler.replay(forged, copy.deepcopy(reg))
    ok = (
        cl1['ok'] is True
        and cl1['level'] == 'CL1-digest-consistency'
        and '未重跑对照逻辑' in (cl1.get('note') or '')
        and cl2['ok'] is False
        and 'E-SEMANTIC-MISMATCH' in cl2['problems']
        and cl2['level'] == 'CL2-semantic'
    )
    return ok, ('CL1 诚实放过自洽伪造；CL2 以 %s 检出' % ','.join(cl2['problems'])
                ) if ok else 'CL2 未检出伪造：%s' % cl2['problems']


def c13():
    """宣称：复算前校验判分器文件完整性（改一字节即复算无效）；pass^k 对确定性复算逐字节一致。"""
    import chain
    import dvef_unit as du
    import judge_integrity as ji
    import passk
    import reconciler
    scope = {'mcp:fs': {'authority_level': 'authorize'}}
    ev = lambda ch: {'channel': ch, 'scope_ref': 'mcp:fs',
                     'content_digest': chain.digest({'ak': 'a'}),
                     'action_key': 'a', 'authority_level': 'reference'}
    i, pp, o = reconciler.reconcile([ev('intent')], [ev('action')], scope)
    unit = du.to_dvef_unit(reconciler.seal(i, pp, o), produced_by='claim-check',
                           produced_at='2026-12-25T00:00:00Z')
    man = ji.build_manifest()
    r_ok = du.recompute(unit, scope_registry=scope, judge_manifest=man)
    tmp = tempfile.mkdtemp(prefix='bb_judge_')
    try:
        for f in ji.DEFAULT_FILES:
            shutil.copy2(os.path.join(_ROOT, f), os.path.join(tmp, f))
        with open(os.path.join(tmp, 'reconciler.py'), 'ab') as fh:
            fh.write(b'\n# tampered\n')
        r_bad = du.recompute(unit, scope_registry=scope, judge_manifest=man, judge_dir=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pk = passk.recompute_pass_k(unit, scope_registry=scope, judge_manifest=man, k=3)
    ok = (r_ok['ok'] and r_ok.get('judge_integrity') == 'verified'
          and (not r_bad['ok']) and r_bad.get('judge_integrity') == 'failed'
          and any(p.startswith('E-JUDGE-FILE-MISMATCH') for p in r_bad['problems'])
          and pk['pass^k'] == 1.0 and pk['all_identical'])
    return ok, ('verified / tampered->%s / pass^3=%s' % (
        ','.join(r_bad['problems'][:2]), pk['pass^k'])) if ok else ('judge_integrity=%r bad=%r pk=%r' % (
            r_ok.get('judge_integrity'), r_bad.get('problems'), pk))


CLAIMS = [
    ('两账写入分离：A 账写入者不能写 B 账', c1),
    ('第三方可从两账字节独立重放出判定', c2),
    ('缺失账判 INCONCLUSIVE（不伪装成 MISMATCH）', c3),
    ('单边账判 INCONCLUSIVE', c4),
    ('参数越界必须检出', c5),
    ('适配器不改协议消息结构、无协议/网络依赖', c6),
    ('参数与 A2A parts 只留摘要，原文不落盘', c7),
    ('适配器自测全绿', c8),
    ('边界诚实：进程级隔离，非 OS 账号级', c9),
    ('跨账关联不受两侧序列化差异影响', c10),
    ('判定单元绑定注册表版本：换版即换摘要', c11),
    ('CL2 真语义重放：伪造自洽 MATCH 必被检出', c12),
    ('复算前校验判分器完整性；pass^k 确定性复算逐字节一致', c13),
]

for name, fn in CLAIMS:
    claim(name, fn)

passed = sum(1 for _, ok, _ in RESULTS if ok)
total = len(RESULTS)
print('\n' + '=' * 64)
print('对外宣称核验：%d/%d 通过' % (passed, total))
if passed < total:
    print('\n未通过的主张（禁止写进对外材料）：')
    for name, ok, detail in RESULTS:
        if not ok:
            print('  - %s  -> %s' % (name, detail))
else:
    print('全部主张实测通过，可写入对外材料。')
print('=' * 64)
sys.exit(0 if passed == total else 1)
