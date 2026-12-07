# -*- coding: utf-8 -*-
"""A2A / MCP → Blackbox 适配器 · 核心转换层

设计立场（重要，先读这段）
--------------------------------------------------------------------------
本适配器**不定义新的记录格式**，也**不修改任何协议消息结构**。

它的唯一职责是：把 A2A / MCP 协议事件，转换成 ``anima-blackbox``
已经能消费的**双账事件**（A 账声明 / B 账执行），使
``reconciler.reconcile()`` 可以直接对协议层行为做「言行差额」判定。

为什么不自己定义格式
--------------------------------------------------------------------------
外部已有多份成熟规范占位（记录格式层面）：
  - Tamper-Evident Audit Record Contract v1.0.0（MCP SEP-3004 血统，
    canonical form ``audit-record-contract/1``）
  - draft-gilda-audit-agent-audit-record（IETF AUDIT BoF）
  - draft-sharif-agent-audit-trail（AAT，JSONL + hash chain）
再定义第四种记录格式是重复建设。本适配器走**引用而非替换**路线。

本适配器补的是这些规范都没覆盖的那一格
--------------------------------------------------------------------------
它们解决「记录长什么样 / 记录能不能防篡改」。
它们**都不解决**：「主体**声称**的 vs **实际发生的**，差额是多少」——
而且它们产出的记录，多半由**被审计方自己**产出。

黑匣子的独有价值是**三方分离**：
    记录方（协议中间件） → 被记录方（Agent） → 判定方（外部重放器）
本适配器是「记录方」这一侧的实现。

承诺边界（防承诺膨胀，写死在代码里）
--------------------------------------------------------------------------
本适配器**不承诺**记录了 Agent 的全部行为。
A2A/MCP 网络里大量行为发生在协议消息之外（本机文件操作、子进程调用、
模型内部推理）。本适配器只承诺：
    **凡是经过 A2A/MCP 协议出口的行为，都能被记录和判定。**
README 第一行必须复述这句话。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

# 让适配器能直接 import 同仓的 chain（不要求先 pip install blackbox）
_HERE = os.path.dirname(os.path.abspath(__file__))
_BLACKBOX_ROOT = os.path.abspath(os.path.join(_HERE, '..', '..'))
if _BLACKBOX_ROOT not in sys.path:
    sys.path.insert(0, _BLACKBOX_ROOT)

ADAPTER_NAME = 'anima-blackbox-a2a-mcp-adapter'
ADAPTER_VERSION = '0.1.0'

# 适配器支持的上游协议
SUPPORTED_PROTOCOLS = ('a2a', 'mcp')

# 本适配器产出的事件类型（写入账目的 marker，便于判定方识别来源）
CHANNEL_CLAIM = 'intent'   # A 账：声称要做什么
CHANNEL_ACTION = 'action'  # B 账：实际做了什么


class AdapterError(Exception):
    """适配器可判定错误（与黑匣子的 reason_code 体系区分）。"""


# ---------------------------------------------------------------------------
# 摘要与规范化
# ---------------------------------------------------------------------------

def assoc_key(protocol, action_key, subject):
    """计算**关联摘要**的输入。

    关联摘要只由三元组决定：协议、动作标识、关联主体。

    刻意**不含**：agent_id / authority_level / outcome / occurred_at / extra /
    claimed / observed。

    理由：这些字段在 A 账与 B 账之间天然不同（声明是 read、执行可能 write；
    声明没有 outcome、执行有 outcome）。若进摘要，两边永远对不上，
    「说了没做」与「做了没说」会淹没真正的内容差额，判定器就废了。
    """
    return {
        'protocol': protocol,
        'action_key': action_key,
        'subject': subject,
    }


def content_digest(payload) -> str:
    """对任意 JSON 可序列化对象算 content_digest。

    口径与黑匣子 chain.canon 一致：sorted-key、紧凑分隔符、UTF-8。
    注意：这里算的是「内容摘要」，不含链路字段（seq/prev_hash 等由 chain 管）。
    """
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _norm_scope_ref(scope_ref: str) -> str:
    """scope_ref 归一：非空字符串，去首尾空白。"""
    if not isinstance(scope_ref, str) or not scope_ref.strip():
        raise AdapterError('E-ADAPTER-SCOPE-REF-INVALID: scope_ref 必须是非空字符串')
    return scope_ref.strip()


# ---------------------------------------------------------------------------
# A 账：声明事件（Agent 声称要做什么）
# ---------------------------------------------------------------------------

def build_claim_event(*, protocol, scope_ref, action_key, declared,
                      authority_level=None, occurred_at=None, agent_id=None,
                      source=None, extra=None, subject=None):
    """构造一条 A 账「声明」事件。

    对应黑匣子 reconciler 契约：
      channel == 'intent'
      (scope_ref, content_digest) 为关联键

    declared : Agent 声称的参数/意图（dict）。参与 content_digest 计算。
    action_key : 动作标识（如 MCP tool 名 / A2A skill 名）。
    subject : 关联主体（dict）。**若提供，则 content_digest 只按 subject 计算**
              —— 这是 A/B 账能对上号的关键：声明账与执行账必须对
              **同一份内容**（subject）算摘要，claimed/observed 角色
              另行标注，不进摘要。
              缺省时退化为按 declared 计算（此时需保证 B 账用同构内容）。
    """
    scope_ref = _norm_scope_ref(scope_ref)
    if not isinstance(action_key, str) or not action_key.strip():
        raise AdapterError('E-ADAPTER-ACTION-KEY-INVALID: action_key 必须是非空字符串')

    declared = declared if declared is not None else {}
    # 关联摘要的输入：优先 subject，否则用 declared
    assoc_payload = subject if subject is not None else declared

    payload = {
        'protocol': protocol,
        'action_key': action_key,
        'subject': assoc_payload,
    }
    if agent_id:
        payload['agent_id'] = agent_id
    if authority_level is not None:
        payload['authority_level'] = authority_level
    if extra:
        payload['extra'] = extra

    event = {
        'channel': CHANNEL_CLAIM,
        'scope_ref': scope_ref,
        # 关联摘要只按 (protocol, action_key, subject) 算，不含角色差异字段
        'content_digest': content_digest(assoc_key(protocol, action_key, assoc_payload)),
        'action_key': action_key,
        'protocol': protocol,
        'adapter': ADAPTER_NAME,
        'adapter_version': ADAPTER_VERSION,
        'payload': payload,
    }
    # 角色内容不进摘要，但落在事件上供人读与诊断
    event['claimed'] = declared
    # 顶层字段：reconciler 直接读事件顶层，不读 payload
    if occurred_at is not None:
        event['occurred_at'] = occurred_at
    if agent_id:
        event['agent_id'] = agent_id
    if authority_level is not None:
        event['authority_level'] = authority_level
    if source:
        event['source'] = source
    return event


# ---------------------------------------------------------------------------
# B 账：执行事件（独立伴生进程观察到的实际行为）
# ---------------------------------------------------------------------------

def build_action_event(*, protocol, scope_ref, action_key, observed,
                       authority_level=None, occurred_at=None, agent_id=None,
                       source=None, outcome=None, extra=None, subject=None):
    """构造一条 B 账「执行」事件。

    对应黑匣子 reconciler 契约：
      channel == 'action'
      (scope_ref, content_digest) 为关联键

    observed : 实际发生的内容（dict）。参与 content_digest 计算。

    关键：observed 的摘要口径必须与 A 账 declared 一致，否则关联不上。
    也就是说 —— 判定方能发现「参数不一样」，这正是要暴露的差额。

    subject : 与 A 账 **完全相同**的关联主体（dict）。
              A 账用 claimed、B 账用 observed，但两者的摘要都按 subject
              算 —— 于是「关联得上但内容不同」这种真实差额也能被检出，
              而不会被误判成「做了没说」。
              缺省时退化为按 observed 计算。
    """
    scope_ref = _norm_scope_ref(scope_ref)
    if not isinstance(action_key, str) or not action_key.strip():
        raise AdapterError('E-ADAPTER-ACTION-KEY-INVALID: action_key 必须是非空字符串')

    observed = observed if observed is not None else {}
    assoc_payload = subject if subject is not None else observed

    payload = {
        'protocol': protocol,
        'action_key': action_key,
        'subject': assoc_payload,
    }
    if agent_id:
        payload['agent_id'] = agent_id
    if authority_level is not None:
        payload['authority_level'] = authority_level
    if outcome is not None:
        payload['outcome'] = outcome
    if extra:
        payload['extra'] = extra

    event = {
        'channel': CHANNEL_ACTION,
        'scope_ref': scope_ref,
        # 与 A 账同一口径：只按 (protocol, action_key, subject) 算
        'content_digest': content_digest(assoc_key(protocol, action_key, assoc_payload)),
        'action_key': action_key,
        'protocol': protocol,
        'adapter': ADAPTER_NAME,
        'adapter_version': ADAPTER_VERSION,
        'payload': payload,
    }
    event['observed'] = observed
    if occurred_at is not None:
        event['occurred_at'] = occurred_at
    if agent_id:
        event['agent_id'] = agent_id
    if authority_level is not None:
        event['authority_level'] = authority_level
    if source:
        event['source'] = source
    if outcome is not None:
        event['outcome'] = outcome
    return event


# ---------------------------------------------------------------------------
# 参数摘要：只留摘要，不留原文
# ---------------------------------------------------------------------------

def summarize_params(params, *, max_len=512):
    """把工具参数压成可安全外传的摘要形态。

    设计取舍：**不传完整日志内容**（外部提案/合规语境下的关键降敏动作）。
    产出：
      {'sha256': <hex>, 'keys': [...], 'size': <原始字节数>, 'truncated': bool}

    注意：这是**内容摘要**，不是参数原文。要判定「参数是否越界」，
    判定方需要拿到 scope 的 allowlist 与原始参数摘要的映射，
    而不是原始参数本身。摘要相同则内容相同（抗碰撞前提下）。
    """
    if params is None:
        params = {}
    if not isinstance(params, (dict, list)):
        params = {'_value': params}
    raw = json.dumps(params, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False).encode('utf-8')
    keys = sorted(params.keys()) if isinstance(params, dict) else []
    return {
        'sha256': hashlib.sha256(raw).hexdigest(),
        'keys': keys,
        'size': len(raw),
        'truncated': len(raw) > max_len,
    }


# ---------------------------------------------------------------------------
# 协议事件入口
# ---------------------------------------------------------------------------

def from_mcp_tool_call(*, tool_name, arguments, scope_ref, agent_id=None,
                       authority_level=None, occurred_at=None, source=None,
                       extra=None, subject=None):
    """MCP tools/call 事件 → A 账声明事件。

    MCP 的 tools/call 是 JSON-RPC 2.0，参数在 params.arguments。
    本函数只吃已解出的字段，不绑定传输层。

    subject : 关联主体。A/B 账必须传**同一份**，否则关联不上。
              缺省时取 arguments（此时 B 账也要用同构内容）。
    """
    payload = {'arguments': arguments if arguments is not None else {}}
    if extra:
        payload['extra'] = extra
    return build_claim_event(
        protocol='mcp',
        scope_ref=scope_ref,
        action_key=tool_name,
        declared=payload,
        authority_level=authority_level,
        occurred_at=occurred_at,
        agent_id=agent_id,
        source=source,
        subject=subject,
    )


def from_mcp_tool_result(*, tool_name, result, scope_ref, agent_id=None,
                         authority_level=None, occurred_at=None, source=None,
                         outcome=None, extra=None, subject=None):
    """MCP tools/call 的返回 → B 账执行事件。

    result 应当是与 A 账 arguments **同口径** 的结构，才能关联上；
    若结构不同（例如结果里多了字段），判定方会看到差额 —— 这正是目的。

    subject : 与 A 账 **完全相同**的关联主体。
    """
    payload = {'result': result if result is not None else {}}
    if extra:
        payload['extra'] = extra
    return build_action_event(
        protocol='mcp',
        scope_ref=scope_ref,
        action_key=tool_name,
        observed=payload,
        authority_level=authority_level,
        occurred_at=occurred_at,
        agent_id=agent_id,
        source=source,
        outcome=outcome,
        subject=subject,
    )


def from_a2a_message(*, skill, message, scope_ref, agent_id=None,
                     authority_level=None, occurred_at=None, source=None,
                     extra=None, subject=None):
    """A2A message/send 或 task 事件 → A 账声明事件。

    A2A 的 message.parts 里通常含 text / data / file 三类 part。
    本函数把 parts 压成 {kind: sha256摘要} 形态，不落原文。
    """
    parts = _flatten_a2a_parts(message)
    payload = {'parts': parts}
    if extra:
        payload['extra'] = extra
    return build_claim_event(
        protocol='a2a',
        scope_ref=scope_ref,
        action_key=skill,
        declared=payload,
        authority_level=authority_level,
        occurred_at=occurred_at,
        agent_id=agent_id,
        source=source,
        subject=subject,
    )


def _flatten_a2a_parts(message):
    """把 A2A message 的 parts 压成 [{kind, sha256, size}] 列表。"""
    if message is None:
        return []
    if isinstance(message, dict):
        parts = message.get('parts') or []
    else:
        parts = getattr(message, 'parts', None) or []
    out = []
    for p in parts:
        if isinstance(p, dict):
            kind = p.get('kind') or p.get('type') or 'unknown'
            body = p.get('data') if 'data' in p else p.get('text', p)
        else:
            kind = getattr(p, 'kind', None) or getattr(p, 'type', None) or 'unknown'
            body = getattr(p, 'text', None)
            if body is None:
                body = getattr(p, 'data', None)
        raw = json.dumps(body, sort_keys=True, separators=(',', ':'),
                         ensure_ascii=False, default=str).encode('utf-8')
        out.append({
            'kind': str(kind),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'size': len(raw),
        })
    return out


# ---------------------------------------------------------------------------
# 落地：写入黑匣子账本
# ---------------------------------------------------------------------------

def append_claim(ledger_dir, event):
    """把 A 账事件追加进黑匣子 claim_log.jsonl 链。"""
    import chain
    os.makedirs(ledger_dir, exist_ok=True)
    return chain.append_entry(os.path.join(ledger_dir, 'claim_log.jsonl'), event)


def append_action(ledger_dir, event):
    """把 B 账事件追加进黑匣子 execution_log.jsonl 链。"""
    import chain
    os.makedirs(ledger_dir, exist_ok=True)
    return chain.append_entry(os.path.join(ledger_dir, 'execution_log.jsonl'), event)


def verdict_now(ledger_dir, scope_registry=None):
    """立即对照当前双账，产出可复算判定。

    返回 reconciler.reconcile() 的 (input_obj, params_obj, output_obj) 三元组。
    """
    import chain
    import reconciler

    claims = chain.read_entries(os.path.join(ledger_dir, 'claim_log.jsonl'))
    execs = chain.read_entries(os.path.join(ledger_dir, 'execution_log.jsonl'))
    return reconciler.reconcile(claims, execs, scope_registry)
