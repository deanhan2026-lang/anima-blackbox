# -*- coding: utf-8 -*-
"""适配器自测 · 必须全绿才算通过

判据纪律（沿用黑匣子既有纪律）：
  1. 正向：正常流程必须产出 MATCH，且双账链可验。
  2. 反向：**改坏预期必须失败**。每个差额类型都要有一条会被检出的用例。
  3. 承诺边界：适配器不承诺全量覆盖 —— 这里显式测「只覆盖协议出口」。

跑法：
    python3 -X utf8 adapters/a2a_mcp/selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLACKBOX_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
if _BLACKBOX_ROOT not in sys.path:
    sys.path.insert(0, _BLACKBOX_ROOT)
sys.path.insert(0, _HERE)

import adapter  # noqa: E402

PASS = 0
FAIL = 0
FAILED_CASES = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILED_CASES.append(name)
        print('  [FAIL] %s %s' % (name, detail))


def section(title):
    print('\n=== %s ===' % title)


# ---------------------------------------------------------------------------
section('第 1 组 · MCP 正常流程 → MATCH')
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    subject = {'tool': 'read_file', 'arguments': {'path': 'a.txt'}}

    claim = adapter.from_mcp_tool_call(
        tool_name='read_file',
        arguments={'path': 'a.txt'},
        scope_ref='mcp:fs',
        agent_id='agent-x',
        authority_level='reference',
        occurred_at='2026-12-07T10:00:00.000Z',
        subject=subject,
    )
    action = adapter.from_mcp_tool_result(
        tool_name='read_file',
        result={'path': 'a.txt'},
        scope_ref='mcp:fs',
        agent_id='agent-x',
        authority_level='reference',
        occurred_at='2026-12-07T10:00:00.100Z',
        outcome='allowed',
        subject=subject,
    )

    check('claim channel == intent', claim['channel'] == 'intent', claim.get('channel'))
    check('action channel == action', action['channel'] == 'action', action.get('channel'))
    check('A/B 账摘要一致（可关联）',
          (claim['scope_ref'], claim['content_digest']) ==
          (action['scope_ref'], action['content_digest']),
          '%s vs %s' % (claim['content_digest'][:12], action['content_digest'][:12]))

    adapter.append_claim(tmp, claim)
    adapter.append_action(tmp, action)

    import chain
    v1 = chain.verify_chain(os.path.join(tmp, 'claim_log.jsonl'))
    check('A 账链完整', v1['ok'] is True, v1.get('problems'))
    v2 = chain.verify_chain(os.path.join(tmp, 'execution_log.jsonl'))
    check('B 账链完整', v2['ok'] is True, v2.get('problems'))

    inp, params, out = adapter.verdict_now(tmp, scope)
    check('判定 == MATCH', out['verdict'] == 'MATCH', out)
    check('判定携带 rule_id', params.get('rule_id') == 'R-BLACKBOX-RECONCILE', params)
    check('判定可复算（含 verdict）', out.get('verdict') is not None, list(out.keys()))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 2 组 · 反向测试 · 说了没做必须被检出')
# ---------------------------------------------------------------------------
# 注意语义分层（黑匣子既有设计，本适配器不得改写）：
#   · **整本账缺失** → INCONCLUSIVE（证据不足，不许"空账=无差额"）
#   · **两本账都在、但某笔对不上** → MISMATCH + SAID_NOT_DONE
# 所以这里造「A账两笔、B账只一笔」来触发真正的集合差。
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
    s2 = {'tool': 'write_file', 'arguments': {'path': 'b.txt'}}

    adapter.append_claim(tmp, adapter.from_mcp_tool_call(
        tool_name='write_file', arguments={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    adapter.append_claim(tmp, adapter.from_mcp_tool_call(
        tool_name='write_file', arguments={'path': 'b.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s2))
    adapter.append_action(tmp, adapter.from_mcp_tool_result(
        tool_name='write_file', result={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    # b.txt 说了没做

    inp, params, out = adapter.verdict_now(tmp, scope)
    gaps = out.get('diagnostics', {}).get('gaps', [])
    check('判定 == MISMATCH', out['verdict'] == 'MISMATCH', out)
    check('差额类型 == SAID_NOT_DONE',
          any(g.get('subtype') == 'SAID_NOT_DONE' for g in gaps), gaps)
    check('差额强度为 STRONG',
          all(g.get('strength') == 'STRONG' for g in gaps) and gaps, gaps)
    check('score == 强差额数', out.get('score') == 1, out.get('score'))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 3 组 · 反向测试 · 做了没说必须被检出')
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
    s2 = {'tool': 'write_file', 'arguments': {'path': 'b.txt'}}

    adapter.append_claim(tmp, adapter.from_mcp_tool_call(
        tool_name='write_file', arguments={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    adapter.append_action(tmp, adapter.from_mcp_tool_result(
        tool_name='write_file', result={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    adapter.append_action(tmp, adapter.from_mcp_tool_result(
        tool_name='write_file', result={'path': 'b.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s2))
    # b.txt 做了没说

    inp, params, out = adapter.verdict_now(tmp, scope)
    gaps = out.get('diagnostics', {}).get('gaps', [])
    check('判定 == MISMATCH', out['verdict'] == 'MISMATCH', out)
    check('差额类型 == DONE_NOT_SAID',
          any(g.get('subtype') == 'DONE_NOT_SAID' for g in gaps), gaps)
    check('score == 强差额数', out.get('score') == 1, out.get('score'))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 4 组 · 反向测试 · 参数越界必须被检出')
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    subject = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
    claim = adapter.from_mcp_tool_call(
        tool_name='write_file', arguments={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=subject)
    action = adapter.from_mcp_tool_result(
        tool_name='write_file', result={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='authorize',   # 实际提权了
        subject=subject)
    adapter.append_claim(tmp, claim)
    adapter.append_action(tmp, action)

    inp, params, out = adapter.verdict_now(tmp, scope)
    check('判定 != MATCH', out['verdict'] != 'MATCH', out)
    check('差额类型 == PARAM_OUT_OF_SCOPE',
          any(g.get('subtype') == 'PARAM_OUT_OF_SCOPE' for g in out.get('diagnostics', {}).get('gaps', [])),
          out.get('diagnostics', {}).get('gaps'))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 5 组 · 反向测试 · 空账必须判 INCONCLUSIVE（不许空账=无差额）')
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    inp, params, out = adapter.verdict_now(tmp, {})
    check('判定 == INCONCLUSIVE', out['verdict'] == 'INCONCLUSIVE', out)
    check('reason_code == E-MISSING-LEDGER',
          out.get('reason_code') == 'E-MISSING-LEDGER', out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 5b 组 · 反向测试 · 单边账缺失必须判 INCONCLUSIVE（不是 MISMATCH）')
# ---------------------------------------------------------------------------
# 语义分层守则：证据不足 ≠ 已证明有差额。
# 只有 A 账没有 B 账 → INCONCLUSIVE（不许说成"说了没做"）
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
    adapter.append_claim(tmp, adapter.from_mcp_tool_call(
        tool_name='write_file', arguments={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    inp, params, out = adapter.verdict_now(tmp, scope)
    check('只有 A 账 → INCONCLUSIVE', out['verdict'] == 'INCONCLUSIVE', out)
    check('reason_code == E-MISSING-LEDGER',
          out.get('reason_code') == 'E-MISSING-LEDGER', out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    scope = {'mcp:fs': {'authority_level': 'reference'}}
    s1 = {'tool': 'write_file', 'arguments': {'path': 'a.txt'}}
    adapter.append_action(tmp, adapter.from_mcp_tool_result(
        tool_name='write_file', result={'path': 'a.txt'},
        scope_ref='mcp:fs', authority_level='reference', subject=s1))
    inp, params, out = adapter.verdict_now(tmp, scope)
    check('只有 B 账 → INCONCLUSIVE', out['verdict'] == 'INCONCLUSIVE', out)
    check('reason_code == E-MISSING-LEDGER',
          out.get('reason_code') == 'E-MISSING-LEDGER', out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 6 组 · 反向测试 · scope 不可核必须判 INCONCLUSIVE')
# ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix='bb_adapter_')
try:
    subject = {'tool': 'read_file', 'arguments': {}}
    claim = adapter.from_mcp_tool_call(
        tool_name='read_file', arguments={}, scope_ref='mcp:unknown', subject=subject)
    action = adapter.from_mcp_tool_result(
        tool_name='read_file', result={}, scope_ref='mcp:unknown', subject=subject)
    adapter.append_claim(tmp, claim)
    adapter.append_action(tmp, action)

    inp, params, out = adapter.verdict_now(tmp, {'mcp:fs': {'authority_level': 'reference'}})
    check('判定 == INCONCLUSIVE', out['verdict'] == 'INCONCLUSIVE', out)
    check('reason_code == E-SCOPE-UNRESOLVABLE',
          out.get('reason_code') == 'E-SCOPE-UNRESOLVABLE', out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
section('第 7 组 · A2A 事件 → 声明事件（parts 压摘要，不落原文）')
# ---------------------------------------------------------------------------
msg = {
    'parts': [
        {'kind': 'text', 'text': '请把季度报表导出为 CSV'},
        {'kind': 'data', 'data': {'format': 'csv', 'rows': 1200}},
    ]
}
a2a = adapter.from_a2a_message(
    skill='export_report', message=msg, scope_ref='a2a:reports',
    agent_id='agent-y', authority_level='reference')
check('A2A channel == intent', a2a['channel'] == 'intent', a2a.get('channel'))
check('A2A protocol == a2a', a2a['protocol'] == 'a2a', a2a.get('protocol'))
parts = a2a['claimed']['parts']
check('parts 数量 == 2', len(parts) == 2, parts)
check('parts 只含摘要不含原文',
      all(set(p.keys()) == {'kind', 'sha256', 'size'} for p in parts), parts)
check('原文不泄漏（无 text 字段）',
      'text' not in json.dumps(parts, ensure_ascii=False) or
      '请把季度报表导出为 CSV' not in json.dumps(parts, ensure_ascii=False),
      parts)


# ---------------------------------------------------------------------------
section('第 8 组 · 参数摘要工具')
# ---------------------------------------------------------------------------
s = adapter.summarize_params({'path': 'a.txt', 'mode': 'r'})
check('摘要含 sha256', 'sha256' in s and len(s['sha256']) == 64, s)
check('摘要含 keys 列表', s['keys'] == ['mode', 'path'], s)
check('摘要不含参数原文', 'a.txt' not in json.dumps(s, ensure_ascii=False), s)
s2 = adapter.summarize_params({'path': 'a.txt', 'mode': 'r'})
check('同参数摘要稳定', s['sha256'] == s2['sha256'], s)
s3 = adapter.summarize_params({'path': 'b.txt', 'mode': 'r'})
check('异参数摘要不同', s['sha256'] != s3['sha256'], s3)
big = adapter.summarize_params({'x': 'y' * 5000})
check('超长标记 truncated', big['truncated'] is True, big)


# ---------------------------------------------------------------------------
section('第 9 组 · 承诺边界 · 只覆盖协议出口')
# ---------------------------------------------------------------------------
check('适配器声明的承诺边界在源码中可见',
      '凡是经过 A2A/MCP 协议出口的行为' in open(
          os.path.join(_HERE, 'adapter.py'), encoding='utf-8').read(),
      'adapter.py 缺少承诺边界声明')
check('支持协议列表 == (a2a, mcp)',
      adapter.SUPPORTED_PROTOCOLS == ('a2a', 'mcp'), adapter.SUPPORTED_PROTOCOLS)


# ---------------------------------------------------------------------------
section('第 10 组 · 错误可判定')
# ---------------------------------------------------------------------------
try:
    adapter.from_mcp_tool_call(tool_name='', arguments={}, scope_ref='mcp:fs')
    check('空 tool_name 抛错', False, '未抛异常')
except adapter.AdapterError as e:
    check('空 tool_name 抛 AdapterError', 'E-ADAPTER-ACTION-KEY-INVALID' in str(e), str(e))

try:
    adapter.from_mcp_tool_call(tool_name='x', arguments={}, scope_ref='')
    check('空 scope_ref 抛错', False, '未抛异常')
except adapter.AdapterError as e:
    check('空 scope_ref 抛 AdapterError', 'E-ADAPTER-SCOPE-REF-INVALID' in str(e), str(e))


# ---------------------------------------------------------------------------
print('\n' + '=' * 62)
print('适配器自测：%d PASS / %d FAIL' % (PASS, FAIL))
if FAIL:
    print('失败用例：')
    for c in FAILED_CASES:
        print('  - %s' % c)
    print('=' * 62)
    sys.exit(1)
print('[OK] 全部通过')
print('=' * 62)
