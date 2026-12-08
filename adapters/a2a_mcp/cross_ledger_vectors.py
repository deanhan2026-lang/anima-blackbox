# -*- coding: utf-8 -*-
"""跨账关联的规范化分歧向量 · 可复算实证

这个向量回答一个具体问题：**当"声称"和"实际"由不同实现写出时，
怎么保证它们还能对上号？**

背景
----
黑匣子的对照器靠 (scope_ref, content_digest) 关联两账。如果两侧各自
用本地的 JSON 序列化方式算摘要，同一��内容会算出两个不同的摘要，
于是明明是同一件事，却被判成 SAID_NOT_DONE + DONE_NOT_SAID 两条差额。

这不是假想。JSON 序列化在实现之间本来就不一致：

  - ``ensure_ascii`` True/False  → 非 ASCII 字符的转义方式不同
  - ``1.0`` vs ``1``             → 数字的整数化规则不同
  - 键序（码点 vs UTF-16 码元）→ 含 U+E000–U+FFFF 字符时不同

社区正在处理同一类问题（见 A2A #2576 关于 canonicalization 分歧的讨论）。
本向量给出一个具体的、可复算的样例，并给出**唯一正确的解法**：
关联摘要必须由两侧调用**同一个**函数算出，而不是各自序列化。

跑法：python3 -X utf8 adapters/a2a_mcp/cross_ledger_vectors.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
for p in (_ROOT, _HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import adapter  # noqa: E402

PASS = 0
FAIL = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  [FAIL] %s %s' % (name, detail))


def digest_with(obj, ensure_ascii):
    """模拟「各自序列化」：每个实现用自己那套 JSON 规则算摘要。"""
    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=ensure_ascii).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
print('\n=== 向量 1：非 ASCII 路径 · 各自序列化必然对不上 ===')
# ---------------------------------------------------------------------------
subject_non_ascii = {
    'tool': 'write_file',
    'arguments': {'path': '/报表/q3.csv'},
}
d_false = digest_with(subject_non_ascii, False)
d_true = digest_with(subject_non_ascii, True)
print('  ensure_ascii=False -> %s' % d_false[:32])
print('  ensure_ascii=True  -> %s' % d_true[:32])
check('两种序列化口径产出不同摘要（问题真实存在）', d_false != d_true)

claim = adapter.from_mcp_tool_call(
    tool_name='write_file', arguments={'path': '/报表/q3.csv'},
    scope_ref='mcp:fs', authority_level='reference', subject=subject_non_ascii)
action = adapter.from_mcp_tool_result(
    tool_name='write_file', result={'path': '/报表/q3.csv'},
    scope_ref='mcp:fs', authority_level='reference', subject=subject_non_ascii)
check('适配器：A/B 两账摘要一致（单一口径）',
      claim['content_digest'] == action['content_digest'],
      '%s vs %s' % (claim['content_digest'][:12], action['content_digest'][:12]))
check('适配器摘要 ≠ 任一"各自序列化"结果（证明确实走统一函数）',
      claim['content_digest'] not in (d_false, d_true))


# ---------------------------------------------------------------------------
print('\n=== 向量 2：数字 1.0 vs 1 ===')
# ---------------------------------------------------------------------------
d_float = digest_with({'n': 1.0}, False)
d_int = digest_with({'n': 1}, False)
check('1.0 与 1 摘要不同（各自序列化的第二个分歧点）', d_float != d_int)

s_num = {'tool': 'write', 'arguments': {'count': 1}}
c2 = adapter.from_mcp_tool_call(
    tool_name='write', arguments={'count': 1},
    scope_ref='mcp:fs', authority_level='reference', subject=s_num)
a2 = adapter.from_mcp_tool_result(
    tool_name='write', result={'count': 1},
    scope_ref='mcp:fs', authority_level='reference', subject=s_num)
check('适配器：数值型 subject 两账仍一致', c2['content_digest'] == a2['content_digest'])


# ---------------------------------------------------------------------------
print('\n=== 向量 3：键序分歧（含 U+E000–U+FFFF 区间字符）===')
# ---------------------------------------------------------------------------
# 这些码点在 UTF-8 里是 3 字节，在 UTF-16 里是代理对，键序会分叉。
s_key = {'tool': 'x', 'a\ue000': 1, 'a\U0001f600': 2}
d_code = json.dumps(s_key, sort_keys=True, separators=(',', ':'),
                    ensure_ascii=False).encode('utf-8')
print('  码点序字节: %s' % d_code[:60].decode('utf-8', 'replace'))
check('含代理区字符的 subject 在适配器下两账一致',
      adapter.from_mcp_tool_call(
          tool_name='x', arguments=s_key, scope_ref='mcp:fs',
          authority_level='reference', subject=s_key)['content_digest'] ==
      adapter.from_mcp_tool_result(
          tool_name='x', result=s_key, scope_ref='mcp:fs',
          authority_level='reference', subject=s_key)['content_digest'])


# ---------------------------------------------------------------------------
print('\n=== 向量 4：反例 —— subject 不同必须算出不同摘要 ===')
# ---------------------------------------------------------------------------
s_a = {'tool': 'write', 'arguments': {'path': 'a.txt'}}
s_b = {'tool': 'write', 'arguments': {'path': 'b.txt'}}
da = adapter.from_mcp_tool_call(
    tool_name='write', arguments={'path': 'a.txt'}, scope_ref='mcp:fs',
    authority_level='reference', subject=s_a)['content_digest']
db = adapter.from_mcp_tool_call(
    tool_name='write', arguments={'path': 'b.txt'}, scope_ref='mcp:fs',
    authority_level='reference', subject=s_b)['content_digest']
check('不同 subject 摘要不同（不能误关联）', da != db, '%s vs %s' % (da[:12], db[:12]))


# ---------------------------------------------------------------------------
print('\n=== 向量 5：角色差异字段不得影响关联摘要 ===')
# ---------------------------------------------------------------------------
# 声明与执行的 authority_level / outcome / agent_id 天然不同，
# 若进摘要则两账永远对不上。
c5 = adapter.from_mcp_tool_call(
    tool_name='write', arguments={'path': 'a.txt'}, scope_ref='mcp:fs',
    agent_id='agent-1', authority_level='reference', subject=s_a)
a5 = adapter.from_mcp_tool_result(
    tool_name='write', result={'path': 'a.txt'}, scope_ref='mcp:fs',
    agent_id='agent-2', authority_level='authorize', outcome='allowed',
    subject=s_a)
check('agent_id 不同但摘要相同（角色字段不进摘要）',
      c5['content_digest'] == a5['content_digest'])
check('agent_id 不同但都被记录（角色信息不丢）',
      c5.get('agent_id') == 'agent-1' and a5.get('agent_id') == 'agent-2')
check('authority_level 不同但摘要相同（否则越界无法检出）',
      c5['content_digest'] == a5['content_digest'])
check('authority_level 不同但都在事件顶层（判定器要读得到）',
      c5.get('authority_level') == 'reference' and
      a5.get('authority_level') == 'authorize')


# ---------------------------------------------------------------------------
print('\n' + '=' * 66)
print('跨账关联向量：%d PASS / %d FAIL' % (PASS, FAIL))
if FAIL:
    print('失败用例：')
    for c in FAILED:
        print('  - %s' % c)
    print('=' * 66)
    sys.exit(1)
print('[OK] 全部通过')
print('结论：关联摘要必须由两侧调用同一个函数算出，不能各自序列化。')
print('=' * 66)
