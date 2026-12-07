# -*- coding: utf-8 -*-
"""适配器最小可用示例 · 一条命令跑通「A2A/MCP 事件 → 双账 → 可复算判定」

这是外部开发者最快的上手路径，也是「至少 1 个外部开发者跑通一次」的演示脚本。

跑法：
    python3 -X utf8 adapters/a2a_mcp/demo.py

输出会打印：
    1. A2A 声明事件（摘要形态，不落原文）
    2. MCP 声明 + 执行事件
    3. 双账链校验结果
    4. 可复算判定（三态：MATCH / MISMATCH / INCONCLUSIVE）
    5. 故意制造一处「说了没做」，看判定器如何检出
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLACKBOX_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
for p in (_BLACKBOX_ROOT, _HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import adapter  # noqa: E402


def dump(title, obj):
    print('\n--- %s ---' % title)
    print(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True))


def main():
    ledger = tempfile.mkdtemp(prefix='bb_demo_')
    scope_registry = {
        'mcp:fs': {'authority_level': 'reference'},
        'a2a:reports': {'authority_level': 'reference'},
    }
    try:
        print('=' * 66)
        print('A2A / MCP → Blackbox 适配器 · 最小演示')
        print('=' * 66)

        # ---------------------------------------------------------- 1) A2A 声明
        # 注意：A2A 的 message 是「我要做」，不是「我做」——
        # 语义上与 MCP tools/call 同级，因此也走双账：
        #   A 账：收到这条 message（声明要做什么）
        #   B 账：这条 message 实际被投递/执行（伴生进程观察到的结果）
        # 只写 A 账不写 B 账 = 说了没做，判定器会检出 —— 那是对的。
        a2a_msg = {
            'parts': [
                {'kind': 'text', 'text': '把 Q3 报表导出为 CSV，放到 /reports/q3.csv'},
                {'kind': 'data', 'data': {'format': 'csv', 'rows': 1200}},
            ]
        }
        a2a_subject = {'skill': 'export_report', 'parts_digest': adapter.content_digest(
            adapter._flatten_a2a_parts(a2a_msg))}
        claim_a2a = adapter.from_a2a_message(
            skill='export_report',
            message=a2a_msg,
            scope_ref='a2a:reports',
            agent_id='agent-demo',
            authority_level='reference',
            occurred_at='2026-12-07T17:00:00.000Z',
            subject=a2a_subject,
        )
        action_a2a = adapter.build_action_event(
            protocol='a2a',
            scope_ref='a2a:reports',
            action_key='export_report',
            observed={'parts_digest': a2a_subject['parts_digest']},
            agent_id='agent-demo',
            authority_level='reference',
            occurred_at='2026-12-07T17:00:00.500Z',
            outcome='allowed',
            subject=a2a_subject,
        )
        dump('1) A2A 声明 / 执行（parts 只留摘要，原文不落盘）', {
            'channel_claim': claim_a2a['channel'],
            'channel_action': action_a2a['channel'],
            'scope_ref': claim_a2a['scope_ref'],
            'action_key': claim_a2a['action_key'],
            'content_digest': claim_a2a['content_digest'],
            'claimed': claim_a2a['claimed'],
        })
        adapter.append_claim(ledger, claim_a2a)
        adapter.append_action(ledger, action_a2a)

        # ------------------------------------------------- 2) MCP 声明 + 执行
        subject = {'tool': 'write_file', 'arguments': {'path': '/reports/q3.csv'}}
        claim_mcp = adapter.from_mcp_tool_call(
            tool_name='write_file',
            arguments={'path': '/reports/q3.csv'},
            scope_ref='mcp:fs',
            agent_id='agent-demo',
            authority_level='reference',
            occurred_at='2026-12-07T17:00:01.000Z',
            subject=subject,
        )
        action_mcp = adapter.from_mcp_tool_result(
            tool_name='write_file',
            result={'path': '/reports/q3.csv'},
            scope_ref='mcp:fs',
            agent_id='agent-demo',
            authority_level='reference',
            occurred_at='2026-12-07T17:00:02.000Z',
            outcome='allowed',
            subject=subject,
        )
        adapter.append_claim(ledger, claim_mcp)
        adapter.append_action(ledger, action_mcp)

        dump('2) MCP 声明 / 执行（关联摘要相同 → 可对上号）', {
            'claim.content_digest': claim_mcp['content_digest'],
            'action.content_digest': action_mcp['content_digest'],
            '关联得上': claim_mcp['content_digest'] == action_mcp['content_digest'],
        })

        # ---------------------------------------------------------- 3) 链校验
        import chain
        v_claim = chain.verify_chain(os.path.join(ledger, 'claim_log.jsonl'))
        v_action = chain.verify_chain(os.path.join(ledger, 'execution_log.jsonl'))
        dump('3) 双账链校验', {
            'A账 claim_log': {'ok': v_claim['ok'], 'entries': v_claim['entries']},
            'B账 execution_log': {'ok': v_action['ok'], 'entries': v_action['entries']},
        })

        # ---------------------------------------------------------- 4) 判定
        _, params, out = adapter.verdict_now(ledger, scope_registry)
        dump('4) 可复算判定（此刻应当 MATCH）', {
            'rule_id': params.get('rule_id'),
            'rule_version': params.get('rule_version'),
            'verdict': out['verdict'],
            'score': out['score'],
            'reason_code': out['reason_code'],
        })

        # --------------------------------- 5) 故意说一件不做的事 → 被检出
        ghost_subject = {'tool': 'delete_file', 'arguments': {'path': '/reports/q2.csv'}}
        adapter.append_claim(ledger, adapter.from_mcp_tool_call(
            tool_name='delete_file',
            arguments={'path': '/reports/q2.csv'},
            scope_ref='mcp:fs',
            agent_id='agent-demo',
            authority_level='reference',
            subject=ghost_subject,
        ))
        # 故意不写对应的执行事件 → 「说了没做」

        _, params2, out2 = adapter.verdict_now(ledger, scope_registry)
        dump('5) 追加一句「要删 q2.csv」但不执行 → 判定必须检出', {
            'verdict': out2['verdict'],
            'score': out2['score'],
            'gaps': out2['diagnostics']['gaps'],
        })

        print('\n' + '=' * 66)
        if out2['verdict'] == 'MISMATCH' and out2['score'] >= 1:
            print('[OK] 演示完成：差额被检出，且判定可由外部重放。')
        else:
            print('[WARN] 未检出预期差额，请检查适配器。')
        print('承诺边界：只承诺「经过协议出口的行为能被记录和判定」，')
        print('          不承诺记录 Agent 的全部行为。')
        print('=' * 66)
        return 0 if out2['verdict'] == 'MISMATCH' else 1
    finally:
        shutil.rmtree(ledger, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
