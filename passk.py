# -*- coding: utf-8 -*-
"""passk.py · pass^k 稳定性度量与确定性复算的多轮校验（2026-12-25）

来源（2026-12 评测方法学）：Appen 六项检查 / SWE-Bench Pro V2 把「Pass@1」换成
「pass^k」——同一题独立跑 k 次、**k 次全过才算过**。Pass@1 只看一次，分不清
「稳定判对」与「碰巧判对」；pass^k 把偶然性从分数里挤出去。

两种用法：
  1) 随机/多轮判分器（LLM judge、采样型 agent）：
       outcomes = [[True, True, False], [True, True, True]]   # 2 题 × 3 轮
       pass_at_1 = 5/6 = 0.833   pass^k = 1/2 = 0.5   不稳定的那题被扣掉
  2) 确定性判分器（本仓 reconciler / dvef_unit.recompute）：
       确定性判分器的 pass^k 必须 = pass@1 = 1.0 且 k 轮结果逐字节一致；
       任何一轮漂移 ⇒ 说明判分器/环境不是确定性的（哈希随机化、隐式时间、
       外部状态泄漏……），pass^k 掉下来且 flaky 标记该题。

本模块不重写判分逻辑：recompute_pass_k() 直接调 dvef_unit.recompute() k 次。
"""
import argparse
import json
import sys


def pass_at_1(outcomes):
    """outcomes: 每题 k 轮布尔列表。返回一次性通过率（按轮平均）。"""
    flat = [bool(x) for row in outcomes for x in row]
    return (sum(1 for x in flat if x) / len(flat)) if flat else 0.0


def pass_k(outcomes):
    """k 次全过才算过。返回逐题明细 + 聚合 pass^k + 不稳定题清单。"""
    rows = [[bool(x) for x in row] for row in outcomes]
    k = min(len(r) for r in rows) if rows else 0
    if k == 0:
        return {'k': 0, 'pass@1': 0.0, 'pass^k': 0.0, 'flaky_cases': [], 'stable': False,
                'per_case': []}
    per = []
    flaky = []
    for i, r in enumerate(rows):
        all_pass = all(r)
        same = all(x == r[0] for x in r)
        if not same:
            flaky.append(i)
        per.append({'case': i, 'trials': r, 'all_pass': all_pass, 'stable': same})
    n = len(rows)
    return {
        'k': k,
        'pass@1': sum(sum(1 for x in r if x) for r in rows) / float(n * k),
        'pass^k': sum(1 for r in rows if all(r)) / float(n),
        'flaky_cases': flaky,
        'stable': not flaky,
        'per_case': per,
    }


def run_trials(runner, case, k):
    """同一题同一入参独立跑 k 轮，返回布尔列表（runner 返回真值即通过）。"""
    return [bool(runner(case)) for _ in range(k)]


_KEY = ('ok', 'problems', 'level', 'judge_integrity')


def _sig(res):
    return json.dumps({k: res.get(k) for k in _KEY}, sort_keys=True, ensure_ascii=False)


def recompute_pass_k(unit, scope_registry=None, judge_manifest=None, judge_dir=None, k=3):
    """确定性复算的 pass^k：同单元跑 k 次，要求每次都 ok 且四要素完全一致。"""
    import dvef_unit as du
    runs = [du.recompute(unit, scope_registry=scope_registry,
                         judge_manifest=judge_manifest, judge_dir=judge_dir)
            for _ in range(k)]
    sigs = [_sig(r) for r in runs]
    identical = all(s == sigs[0] for s in sigs)
    par1 = sum(1 for r in runs if r.get('ok')) / float(k) if k else 0.0
    pk = 1.0 if (identical and all(r.get('ok') for r in runs)) else 0.0
    return {'k': k, 'pass@1': par1, 'pass^k': pk, 'all_identical': identical,
            'judge_integrity': runs[0].get('judge_integrity') if runs else None,
            'sigs': sigs}


def self_test():
    ok = True

    def ck(name, cond, detail=''):
        nonlocal ok
        print(('  PASS ' if cond else '  FAIL ') + name + ('' if cond else ' | ' + str(detail)))
        ok = ok and bool(cond)

    # 1) 稳定判分器：2 题 × 3 轮全过
    r = pass_k([[True, True, True], [True, True, True]])
    ck('稳定：pass^3=1.0', r['pass^k'] == 1.0 and r['stable'] and r['flaky_cases'] == [], r)
    # 2) 不稳定判分器：一题偶发失败
    r = pass_k([[True, True, False], [True, True, True]])
    ck('不稳定：pass@1≈0.833 而 pass^3=0.5', abs(r['pass@1'] - 5 / 6.0) < 1e-9
       and r['pass^k'] == 0.5 and r['flaky_cases'] == [0], r)
    ck('不稳定被标出', r['stable'] is False)
    # 3) 全败
    r = pass_k([[False, False], [False, False]])
    ck('全败：pass@1=0 pass^k=0', r['pass@1'] == 0.0 and r['pass^k'] == 0.0)
    # 4) run_trials 跑 k 次
    calls = []
    def runner(c):
        calls.append(c)
        return c == 'x'
    ck('run_trials 调 k 次且判对', run_trials(runner, 'x', 4) == [True] * 4 and len(calls) == 4)
    # 5) 空输入不崩
    ck('空输入返回 k=0 且 stable=False', pass_k([])['k'] == 0 and pass_k([])['stable'] is False)

    # 6) recompute_pass_k：真实单元 k=5 确定性
    import os
    import chain
    import reconciler as rc
    import dvef_unit as du
    scope = {'s1': {'authority_level': 'authorize'}}
    ev = lambda ch, ak: {'channel': ch, 'scope_ref': 's1',
                         'content_digest': chain.digest({'ak': ak}),
                         'action_key': ak, 'authority_level': 'reference'}
    i, p, o = rc.reconcile([ev('intent', 'a')], [ev('action', 'a')], scope)
    unit = du.to_dvef_unit(rc.seal(i, p, o), produced_by='selftest', produced_at='2026-12-25T00:00:00Z')
    rp = recompute_pass_k(unit, scope_registry=scope, k=5)
    ck('确定性复算 k=5：pass^5=1.0 且五轮逐字节一致',
       rp['pass^k'] == 1.0 and rp['all_identical'] and len(set(rp['sigs'])) == 1, rp)
    # 7) 反向：把判定器换成会漂的（此处用未重算摘要的坏单元模拟不稳定判定）
    bad = json.loads(json.dumps(unit))
    bad['output']['score'] = 99
    rp2 = recompute_pass_k(bad, scope_registry=scope, k=3)
    ck('坏单元 k=3：pass^3=0（拒绝给分）', rp2['pass^k'] == 0.0, rp2)
    print('\npassk self-test: %s' % ('ALL PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description='pass^k 稳定性度量')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
