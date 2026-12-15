# -*- coding: utf-8 -*-
"""黑匣子端到端核验运行器（MVP runner）

用途：一份两账 JSONL 账本过来后，一条命令完成校验/比对/重放/回执，不临时造脚本；让同一套判据从自测构造事件走到在一条真实事件源上跑通。

三件事（MVP 只验这些）：
  ① 导入真实事件账本 → 校验 append-only 链（seq/prev_hash/entry_hash）
  ② U 盘拔离前后链头哈希比对（物理载体级见证）
  ③ replay() 重放差额判定单元 + 生成核验回执

口径硬约束：
  - 只验证账本完整可复算，不验证事件写入时为真；replay 默认 CL1 摘要级，不等于外部独立复算、不证明判定正确；
  - 只吃账本文件与判定单元，不接真实写入路径、不碰生产。

用法：
  python3 mvp_runner.py --self-test
  python3 mvp_runner.py --verify-ledgers --dir <账本目录> [--legacy-till N]
  python3 mvp_runner.py --detach-check --before '<json头>' --after '<json头>'
  python3 mvp_runner.py --replay --unit <判定单元.json>
  python3 mvp_runner.py --receipt --dir <账本目录> --unit <判定单元.json> --out <回执.md> [--legacy-till N]

  --legacy-till / --legacy-till-claim / --legacy-till-exec：混合口径分段点。
  seq<=N 的条目用 insertion（旧账口径），其后用 sorted；两本账分段点可不同，
  故支持分别指定；单值 --legacy-till 作为两账统一的简写。默认 0=全 sorted。
  分段点由调用方按账本实际情况给定，工具不猜测。
"""
import argparse
import io
import json
import os
import sys

import chain
import reconciler

HERE = os.path.dirname(os.path.abspath(__file__))
LABEL = 'reference-implementation'
DISCLAIMER = ('本回执只证明机制在真实账本上跑通，不构成外部有效性证据，'
              '不证明事件写入时为真，也不证明判定正确')


def verify_ledgers(dirpath, legacy_till=0, legacy_till_claim=None, legacy_till_exec=None):
    """校验两账链完整性，返回结构化结果（不修改文件）。

    修正（端到端真实账本跑通的拦路石）：
      - 旧实现固定用 chain.verify_chain（全 sorted），但混合口径账本
        是混合口径——claim seq1 / execution seq1-6 为 insertion（legacy）、
        其后才 sorted。默认 sorted 会把 7 条真实事件全误报"被改"，这是假差额。
      - 改为显式分段点，由调用方给定、不猜测（chain.verify_chain_segmented 契约）。
        legacy_till 是两账统一简写；legacy_till_claim/exec 可分别覆盖（两账
        分段点可不同）。默认 0=全 sorted，向后兼容 self-test。
      - 口径来源可追溯：账本写入方声明的 canonical 分段点。
    """
    lc = legacy_till if legacy_till_claim is None else legacy_till_claim
    le = legacy_till if legacy_till_exec is None else legacy_till_exec
    out = {}
    for key, fn, till in (('claim', 'claim_log.jsonl', lc),
                          ('execution', 'execution_log.jsonl', le)):
        p = os.path.join(dirpath, fn)
        v = chain.verify_chain_segmented(p, legacy_till=till)
        out[key] = {'file': fn, 'exists': os.path.exists(p), **v}
    return out


def detach_check(before, after):
    """拔离前后链头哈希比对。before/after 都是 {claim_head, execution_head}。"""
    problems = []
    for k in ('claim_head', 'execution_head'):
        b, a = before.get(k), after.get(k)
        if not b or not a:
            problems.append('E-HEAD-MISSING: %s 缺失' % k)
        elif b != a:
            problems.append('E-HEAD-DRIFT: %s 拔离前后不一致' % k)
    return {'ok': not problems, 'problems': problems,
            'label': '物理载体级见证（仅证拔离后宿主未改写；拿到载体者物理改写需靠哈希摘要外部比对发现）'}


def replay_unit(unit):
    """外部重放差额判定单元。复用 reconciler.replay，不另造。"""
    r = reconciler.replay(unit)
    r['recomputed_by'] = LABEL
    r['disclaimer'] = DISCLAIMER
    return r


def mock_anchor_check(dirpath, anchor_file):
    """模拟锚定点（评审执行层②）：本地独立文件持两账链头摘要。

    **不是真外部锚定**——输出固定标 anchor_kind=simulated_local，机器可读，防虚标。
    用于 B0 验证"篡改两账后锚点比对失败"这一判据；真锚定是 B2，卡外部节点。
    """
    import hashlib
    heads = {}
    for key, fn in (('claim', 'claim_log.jsonl'), ('execution', 'execution_log.jsonl')):
        v = chain.verify_chain(os.path.join(dirpath, fn))
        heads[key + '_head'] = v.get('head')
    payload = {'heads': heads, 'anchor_kind': 'simulated_local',
               'digest': hashlib.sha256(json.dumps(heads, sort_keys=True).encode('utf-8')).hexdigest()}
    if not os.path.exists(anchor_file):
        with io.open(anchor_file, 'w', encoding='utf-8') as f:
            f.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + '\n')
        return {'status': 'CREATED', 'anchor_kind': 'simulated_local', 'heads': heads,
                'note': '首次创建模拟锚定点。模拟锚定 ≠ 外部锚定；本阶段不宣称外部独立性。'}
    baseline = json.loads(io.open(anchor_file, encoding='utf-8').read().strip())
    mismatches = [k for k, v in baseline['heads'].items() if heads.get(k) != v]
    return {'status': 'OK' if not mismatches else 'ANCHOR_MISMATCH',
            'anchor_kind': 'simulated_local', 'mismatches': mismatches,
            'baseline_heads': baseline['heads'], 'current_heads': heads,
            'note': '模拟锚定 ≠ 外部锚定；本阶段不宣称外部独立性。'}


def make_receipt(dirpath, unit, out_path, observed_at, legacy_till=0,
                 legacy_till_claim=None, legacy_till_exec=None):
    """生成核验回执 markdown。不含明细，只含哈希摘要与结论。"""
    ledgers = verify_ledgers(dirpath, legacy_till=legacy_till,
                             legacy_till_claim=legacy_till_claim,
                             legacy_till_exec=legacy_till_exec)
    heads = {}
    for key, v in ledgers.items():
        heads[key + '_head'] = v.get('head')
    rep = replay_unit(unit)
    lines = [
        '# 黑匣子端到端核验回执',
        '',
        '> 口径：%s。' % DISCLAIMER,
        '',
        '| 项 | 值 |',
        '|---|---|',
                '| 核验标签 | `%s` |' % LABEL,
        '| 观测时间 | %s（由调用方显式给） |' % observed_at,
        '| A 账链 | %d 条，%s |' % (ledgers['claim'].get('entries', 0),
                                 'OK' if ledgers['claim'].get('ok') else 'FAIL'),
        '| B 账链 | %d 条，%s |' % (ledgers['execution'].get('entries', 0),
                                 'OK' if ledgers['execution'].get('ok') else 'FAIL'),
        '| A 账链头 | `%s` |' % heads.get('claim_head'),
        '| B 账链头 | `%s` |' % heads.get('execution_head'),
        '| 差额 verdict | `%s` |' % rep['replayed'].get('verdict'),
        '| 差额 score | %s |' % rep['replayed'].get('score'),
        '| 重放一致性 | %s（%s） |' % ('OK' if rep['ok'] else 'FAIL', rep.get('level')),
        '| 重放问题 | %s |' % (', '.join(rep['problems']) if rep['problems'] else '无'),
        '',
        '## 边界',
        '',
        '1. %s。' % DISCLAIMER,
        '2. 本回执证明的是"机制在真实事件源上跑通"，不是"选择压成立"。',
        '3. 重放器由本参考实现提供——有限深度残余风险不因本回执消失。',
        '4. 回执只含哈希摘要与结论，不含事件明细。',
    ]
    with io.open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return {'ok': rep['ok'], 'receipt': out_path, 'heads': heads}


def self_test():
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix='mvp_selftest_')
    results = []

    def ck(name, cond, detail=''):
        results.append((name, bool(cond)))
        print(('PASS ' if cond else 'FAIL ') + name + ((' | ' + detail) if detail else ''))

    try:
        # 造最小账本
        for fn in ('claim_log.jsonl', 'execution_log.jsonl'):
            p = os.path.join(tmp, fn)
            io.open(p, 'w', encoding='utf-8').write('')
        e1 = chain.append_entry(os.path.join(tmp, 'claim_log.jsonl'),
                                {'channel': 'intent', 'actor_ref': 'actor',
                                 'content_digest': 'a' * 64, 'scope_ref': 's1'})
        e2 = chain.append_entry(os.path.join(tmp, 'execution_log.jsonl'),
                                {'channel': 'action', 'actor_ref': 'actor',
                                 'content_digest': 'a' * 64, 'scope_ref': 's1'})
        v = verify_ledgers(tmp)
        ck('账本链校验 OK', v['claim']['ok'] and v['execution']['ok'])
        ck('真实事件条数可读', v['claim']['entries'] == 1 and v['execution']['entries'] == 1)

        # 混合口径账本必须验得过，
        # 且错误分段点要能检出——防止把真实事件误报"被改"的假差额。
        mix = tempfile.mkdtemp(prefix='mvp_mixedcanon_')
        try:
            for fn in ('claim_log.jsonl', 'execution_log.jsonl'):
                io.open(os.path.join(mix, fn), 'w', encoding='utf-8').write('')
            def append_legacy(path, payload):
                # 手工构造 insertion 口径条目（append_entry 固定 sorted，不改核心）。
                # 关键：真实账本磁盘键序是 sort_keys 序（seq,prev_hash,channel,...），
                # insertion 口径按"读入序"算 = 按这个磁盘序算，故必须以完整键序构造。
                entries = chain.read_entries(path)
                # 复刻旧账 sidecar：写盘 sort_keys=False（保留插入序），
                # entry_hash 按该插入序算（insertion 口径）。
                e = {'seq': len(entries) + 1,
                     'prev_hash': entries[-1]['entry_hash'] if entries else None}
                e.update(payload)
                e['entry_hash'] = chain.digest(
                    {k: v for k, v in e.items() if k != 'entry_hash'}, mode='insertion')
                with io.open(path, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(e, ensure_ascii=False, sort_keys=False) + '\n')
                return e

            append_legacy(os.path.join(mix, 'execution_log.jsonl'),
                          {'channel': 'action', 'actor_ref': 'actor',
                           'content_digest': 'b' * 64, 'scope_ref': 's1'})
            chain.append_entry(os.path.join(mix, 'execution_log.jsonl'),
                               {'channel': 'action', 'actor_ref': 'actor',
                                'content_digest': 'c' * 64, 'scope_ref': 's1'})
            append_legacy(os.path.join(mix, 'claim_log.jsonl'),
                          {'channel': 'intent', 'actor_ref': 'actor',
                           'content_digest': 'b' * 64, 'scope_ref': 's1'})
            v_mix = verify_ledgers(mix, legacy_till_claim=1, legacy_till_exec=1)
            ck('混合口径账本用对分段点 → OK',
               v_mix['claim']['ok'] and v_mix['execution']['ok'],
               'claim=%s exec=%s' % (v_mix['claim'].get('segments'),
                                     v_mix['execution'].get('segments')))
            v_wrong = verify_ledgers(mix)  # 默认全 sorted → seq1 insertion 必不符
            ck('混合口径账本用错分段点 → 检出假差额',
               not v_wrong['claim']['ok'] and not v_wrong['execution']['ok'])
        finally:
            shutil.rmtree(mix, ignore_errors=True)

        before = {'claim_head': e1['entry_hash'], 'execution_head': e2['entry_hash']}
        ck('拔离前后一致 → OK', detach_check(before, dict(before))['ok'])
        bad = detach_check(before, {'claim_head': 'f' * 64, 'execution_head': e2['entry_hash']})
        ck('拔离后哈希漂移 → 检出', not bad['ok'] and 'E-HEAD-DRIFT' in bad['problems'][0])

        unit = reconciler.seal({'claims': [], 'executions': []}, reconciler._params(),
                               {'verdict': 'INCONCLUSIVE', 'score': 0,
                                'reason_code': 'E-MISSING-LEDGER', 'diagnostics': {}})
        r = replay_unit(unit)
        ck('重放带核验口径', LABEL in r['recomputed_by']
           and '外部有效性证据' in r['disclaimer'])
        ck('重放摘要一致', r['ok'])

        receipt_path = os.path.join(tmp, 'receipt.md')
        rec = make_receipt(tmp, unit, receipt_path, '2026-01-01T00:00:00Z')
        text = io.open(receipt_path, encoding='utf-8').read()
        ck('回执生成且带口径', rec['ok'] and LABEL in text
           and '外部有效性证据' in text)
        ck('回执不含明细', 'content_digest' not in text)

        # 评审执行层②：模拟锚定点（不是真外部锚定）
        anchor = os.path.join(tmp, 'mock_anchor.json')
        a1 = mock_anchor_check(tmp, anchor)
        ck('模拟锚点首次创建并标 simulated_local',
           a1['status'] == 'CREATED' and a1['anchor_kind'] == 'simulated_local')
        a2 = mock_anchor_check(tmp, anchor)
        ck('账本未变 → 锚点 OK', a2['status'] == 'OK')
        chain.append_entry(os.path.join(tmp, 'execution_log.jsonl'),
                           {'channel': 'action', 'actor_ref': 'actor',
                            'content_digest': 'b' * 64, 'scope_ref': 's1'})
        a3 = mock_anchor_check(tmp, anchor)
        ck('账本变化 → 锚点检出不匹配', a3['status'] == 'ANCHOR_MISMATCH'
           and 'execution_head' in a3['mismatches'])
        ck('模拟锚点输出不虚标外部独立性',
           '不宣称外部独立性' in a3['note'] and a3['anchor_kind'] == 'simulated_local')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    p = sum(1 for _, ok in results if ok)
    print('\nMVP 骨架自测：%d/%d PASS' % (p, len(results)))
    return 0 if p == len(results) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--verify-ledgers', action='store_true')
    ap.add_argument('--dir')
    ap.add_argument('--detach-check', action='store_true')
    ap.add_argument('--before')
    ap.add_argument('--after')
    ap.add_argument('--replay', action='store_true')
    ap.add_argument('--unit')
    ap.add_argument('--receipt', action='store_true')
    ap.add_argument('--mock-anchor', action='store_true',
                    help='模拟锚定点（本地文件持链头摘要）——不是真外部锚定')
    ap.add_argument('--anchor-file')
    ap.add_argument('--out')
    ap.add_argument('--observed-at', default='UNKNOWN')
    ap.add_argument('--legacy-till', type=int, default=0,
                    help='两账统一混合口径分段点：seq<=N 用 insertion，其后 sorted；0=全 sorted（默认兼容）')
    ap.add_argument('--legacy-till-claim', type=int, default=None,
                    help='A 账单独分段点（覆盖 --legacy-till）')
    ap.add_argument('--legacy-till-exec', type=int, default=None,
                    help='B 账单独分段点（覆盖 --legacy-till）')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.verify_ledgers:
        r = verify_ledgers(a.dir, legacy_till=a.legacy_till,
                           legacy_till_claim=a.legacy_till_claim,
                           legacy_till_exec=a.legacy_till_exec)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if all(v['ok'] for v in r.values()) else 1
    if a.detach_check:
        r = detach_check(json.loads(a.before), json.loads(a.after))
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r['ok'] else 1
    if a.replay:
        unit = json.load(io.open(a.unit, encoding='utf-8'))
        r = replay_unit(unit)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r['ok'] else 1
    if a.receipt:
        unit = json.load(io.open(a.unit, encoding='utf-8'))
        r = make_receipt(a.dir, unit, a.out, a.observed_at, legacy_till=a.legacy_till,
                         legacy_till_claim=a.legacy_till_claim,
                         legacy_till_exec=a.legacy_till_exec)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r['ok'] else 1
    if a.mock_anchor:
        r = mock_anchor_check(a.dir, a.anchor_file)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r['status'] in ('CREATED', 'OK') else 1
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
