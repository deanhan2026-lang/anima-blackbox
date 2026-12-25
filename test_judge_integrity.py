# -*- coding: utf-8 -*-
"""判分器完整性校验 + pass^k 验收测试（2026-12-25）

判据（每条都带阴性对照——只会通过的校验器不算校验）：
  J1  清单生成 + 校验通过；四个判分器文件全部入清单（含 judge_integrity.py 自身）
  J2  recompute(judge_manifest=有效) → ok=True、judge_integrity='verified'、CL2 语义重放
  J3  【阴性】判分器文件被改一字节（临时目录副本）→ verify 报 E-JUDGE-FILE-MISMATCH，
      recompute 判 ok=False、judge_integrity='failed'，且**不重跑对照逻辑**（level 停在 CL1）
  J4  【阴性】清单内 sha 被改 → E-JUDGE-DIGEST-MISMATCH
  J5  【阴性】判分器文件缺失 → E-JUDGE-FILE-MISSING:<name>
  J6  【阴性】清单规则版本与当前判分器不一致 → E-JUDGE-RULE-MISMATCH
  J7  向后兼容：不传 judge_manifest → ok 与原行为一致，judge_integrity='unverified'（诚实标注）
  J8  pass^k：稳定判分器 pass^k=1.0、不稳定判分器 pass^k<pass@1、确定性复算 k=5 逐字节一致

跑法：python -X utf8 test_judge_integrity.py
"""
import copy
import json
import os
import shutil
import sys
import tempfile

import chain
import reconciler as r
import dvef_unit as du
import judge_integrity as ji
import passk

SCOPE = {'s1': {'authority_level': 'authorize'}}
SEED = bytes(range(32))


def ev(channel, ak, scope='s1', authority='reference'):
    return {'channel': channel, 'scope_ref': scope, 'content_digest': chain.digest({'ak': ak}),
            'action_key': ak, 'authority_level': authority}


def make_unit():
    i, p, o = r.reconcile([ev('intent', 'a')], [ev('action', 'a')], SCOPE)
    return du.to_dvef_unit(r.seal(i, p, o), produced_by='test/0.1',
                           produced_at='2026-12-25T00:00:00Z', seed=SEED)


fails = []


def ck(name, cond, detail=''):
    print(('  PASS ' if cond else '  FAIL ') + name + ('' if cond else ' | %r' % (detail,)))
    if not cond:
        fails.append(name)


HERE = os.path.dirname(os.path.abspath(__file__))
unit = make_unit()

print('=== J1 清单生成与校验 ===')
man = ji.build_manifest()
v = ji.verify_manifest(man)
ck('J1a 有效清单校验通过', v['ok'] and not v['problems'], v['problems'])
ck('J1b 四个判分器文件全部入清单（含自身）',
   set(man['files']) == set(ji.DEFAULT_FILES) and 'judge_integrity.py' in man['files'],
   sorted(man['files']))
ck('J1c 清单摘要带 sha256: 前缀', man['files_digest'].startswith('sha256:'), man['files_digest'])

print('=== J2 recompute + 有效清单 → verified ===')
res = du.recompute(unit, scope_registry=SCOPE, judge_manifest=man)
ck('J2a ok=True 且 CL2', res['ok'] and res['level'] == 'CL2-semantic-dvef', res)
ck('J2b judge_integrity=verified', res.get('judge_integrity') == 'verified', res)

print('=== J3 阴性：判分器被改一字节 → 复算无效 ===')
tmp = tempfile.mkdtemp(prefix='judge_int_')
try:
    for f in ji.DEFAULT_FILES:
        shutil.copy2(os.path.join(HERE, f), os.path.join(tmp, f))
    with open(os.path.join(tmp, 'reconciler.py'), 'ab') as f:
        f.write(b'\n# tampered\n')
    v3 = ji.verify_manifest(man, base_dir=tmp)
    ck('J3a verify 报 E-JUDGE-FILE-MISMATCH:reconciler.py',
       (not v3['ok']) and 'E-JUDGE-FILE-MISMATCH:reconciler.py' in v3['problems'], v3['problems'])
    res3 = du.recompute(unit, scope_registry=SCOPE, judge_manifest=man, judge_dir=tmp)
    ck('J3b recompute ok=False', res3['ok'] is False, res3)
    ck('J3c judge_integrity=failed', res3.get('judge_integrity') == 'failed', res3)
    ck('J3d 未重跑对照逻辑（level 未升到 CL2）', res3['level'] == 'CL1-digest-dvef', res3)

    print('=== J5 阴性：判分器文件缺失 ===')
    os.remove(os.path.join(tmp, 'chain.py'))
    v5 = ji.verify_manifest(man, base_dir=tmp)
    ck('J5 报 E-JUDGE-FILE-MISSING:chain.py',
       (not v5['ok']) and any(p.startswith('E-JUDGE-FILE-MISSING:chain.py') for p in v5['problems']),
       v5['problems'])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('=== J4 阴性：清单内 sha 被改 ===')
m4 = copy.deepcopy(man)
first = sorted(m4['files'])[0]
m4['files'][first] = '0' * 64
v4 = ji.verify_manifest(m4)
ck('J4 报 E-JUDGE-DIGEST-MISMATCH（且该文件也 MISMATCH）',
   (not v4['ok']) and 'E-JUDGE-DIGEST-MISMATCH' in v4['problems'], v4['problems'])

print('=== J6 阴性：清单规则版本不一致 ===')
m6 = copy.deepcopy(man)
m6['rule_version'] = '9.9'
v6 = ji.verify_manifest(m6)
ck('J6 报 E-JUDGE-RULE-MISMATCH', (not v6['ok']) and 'E-JUDGE-RULE-MISMATCH' in v6['problems'], v6['problems'])

print('=== J7 向后兼容：不传 manifest ===')
res7 = du.recompute(unit, scope_registry=SCOPE)
ck('J7a ok=True 且仍 CL2', res7['ok'] and res7['level'] == 'CL2-semantic-dvef', res7)
ck('J7b 诚实标注 unverified', res7.get('judge_integrity') == 'unverified', res7)

print('=== J8 pass^k ===')
r8 = passk.pass_k([[True, True, True], [True, True, True]])
ck('J8a 稳定：pass^k=1.0', r8['pass^k'] == 1.0 and r8['stable'], r8)
r8b = passk.pass_k([[True, True, False], [True, True, True]])
ck('J8b 不稳定：pass^k<pass@1 且标出 flaky', r8b['pass^k'] < r8b['pass@1']
   and r8b['flaky_cases'] == [0], r8b)
rp = passk.recompute_pass_k(unit, scope_registry=SCOPE, judge_manifest=man, k=5)
ck('J8c 确定性复算 k=5：pass^5=1.0 五轮逐字节一致',
   rp['pass^k'] == 1.0 and rp['all_identical'] and len(set(rp['sigs'])) == 1, rp)
bad = copy.deepcopy(unit)
bad['output']['score'] = 99
rp2 = passk.recompute_pass_k(bad, scope_registry=SCOPE, judge_manifest=man, k=5)
ck('J8d 坏单元 k=5：pass^5=0', rp2['pass^k'] == 0.0, rp2)
# CLI 回路
man_path = os.path.join(tempfile.gettempdir(), 'judge_manifest_selftest.json')
with open(man_path, 'w', encoding='utf-8') as f:
    f.write(json.dumps(man, ensure_ascii=False, sort_keys=True))
ck('J8e passk --self-test 内嵌自测通过（见下方单独运行）', passk.self_test() == 0)

print('\nRESULT: %s（%d 项失败）' % ('ALL PASS' if not fails else 'FAIL', len(fails)))
sys.exit(1 if fails else 0)
