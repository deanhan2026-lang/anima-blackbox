# -*- coding: utf-8 -*-
"""dvef_unit.py · 把 reconciler 产物转成 DVEF-001 v0.4 正式判定单元（2026-11-26 P2）

定位（纯新增，零改动 chain/ledgers/reconciler/外部验签包）：
  reconciler.seal() 产物是"内部中间格式"——三摘要已封，但不是 DVEF 正式格式：
    - 缺 spec/verdict_id/produced_by/produced_at 等 §4 必填字段；
    - 顶层 spec_version 用的是对照器契约版本('0.1')，而 DVEF 顶层 spec_version
      是格式版本('0.4')——字段语义冲突，不能直接拿去互认；
    - digest 是裸 hex（链内口径），DVEF 判定单元字段要求 'sha256:' 前缀（§6 两种书写层次）；
    - verdict 三态 MATCH/MISMATCH/INCONCLUSIVE ≠ DVEF PASS/FAIL/INCONCLUSIVE；
    - reason_code 是自由错误码 ≠ DVEF §7.1.1 四值封闭枚举；
    - PASS/FAIL 的 output 里保留了 reason_code: None 键——DVEF 硬约束 §4.5
      规定该字段"不得出现"（不得写 null），直接交 DVEF 复算器会 E-REASON；
    - 无 signature/domain/message_sha256（§8）。

映射契约（本模块唯一声明处，封闭、不私加）：
  verdict: MATCH→PASS, MISMATCH→FAIL, INCONCLUSIVE→INCONCLUSIVE
  reason_code（仅 INCONCLUSIVE 出现）:
    E-MISSING-LEDGER        → IN-DATA-MISSING      （任一账缺失=输入证据不足）
    WEAK_SEMANTIC_EVIDENCE  → IN-DATA-MISSING      （只有弱证据=证据不足，评审硬要求）
    E-SCOPE-UNRESOLVABLE    → IN-PARAM-AMBIGUOUS   （scope_ref 不在注册表=判定口径不明）
  未登记的原因码 → E-REASON-UNMAPPED 拒绝转换（宁可失败不可猜）。

诊断信息（output.diagnostics）保留在单元内但**不参与 output_digest**
（§7.1 约定，与 seal 同口径）——可观测但不进摘要。

规范化：RFC 8785 §3.2.3——键按 UTF-16 码元升序（不是 Unicode 码点序！§5 警示框）。
整数按 ECMAScript Number::toString（同 str(int)）；非整数浮点一律拒绝
（判定单元场景不使用浮点，避免跨语言序列化分歧）。

签名：Ed25519（RFC 8032）。验签复用本仓 ed25519_pure.py（RFC 8032 纯标准库实现）；签名方向该包未实现，本模块按 §5.1.6 补——
复用其曲线原语，不改它的文件。message = DOMAIN || 0x00 || SHA-256(canonical(payload))，
message_sha256 对整条 message 取摘要（§8.1，不是对 payload）。

校位（诚实边界）：本模块只是"格式可互认"，recompute() 的语义重放仍是同一实现重跑
（CL2 跨实现互认需外部第二实现，属 B2，未达成）。assurance_claim 缺省不写
（规范默认 SAMPLED），不冒充 FULL_RECOMPUTE。
"""
import hashlib
import json
import os
import sys
import uuid

import chain
import reconciler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ed25519_pure as ed  # noqa: E402

DVEF_SPEC = 'DVEF-001'
DVEF_SPEC_VERSION = '0.4'
DOMAIN = 'DVEF-001-v1'

VERDICT_MAP = {'MATCH': 'PASS', 'MISMATCH': 'FAIL', 'INCONCLUSIVE': 'INCONCLUSIVE'}
DVEF_VERDICTS = ('PASS', 'FAIL', 'INCONCLUSIVE')
REASON_MAP = {
    'E-MISSING-LEDGER': 'IN-DATA-MISSING',
    'WEAK_SEMANTIC_EVIDENCE': 'IN-DATA-MISSING',
    'E-SCOPE-UNRESOLVABLE': 'IN-PARAM-AMBIGUOUS',
    # 2026-11-27 P1a 判定总线贯通：委托归因断点入 DVEF 四值封闭枚举。
    # 断点语义＝A账委托声明与B账实际执行的委托路径不一致（同一事实两真源取值不同）
    # ⇒ IN-SOURCE-CONFLICT（§7.1.1 第4值，不新加枚举——规范禁止实现自行加码）。
    # 不映射到 IN-DATA-MISSING：那会把"两账冲突"降格成"证据不足"，丢掉冲突信号。
    'DELEGATION_LINEAGE_BREAK': 'IN-SOURCE-CONFLICT',
}
DVEF_REASONS = ('IN-DATA-MISSING', 'IN-PARAM-AMBIGUOUS', 'IN-RULE-NA', 'IN-SOURCE-CONFLICT')

_ERROR = (ValueError, TypeError, KeyError)


# ── 规范化（RFC 8785 §3.2.3：UTF-16 码元键序） ──────────────────────

def _canon_str(obj):
    if isinstance(obj, dict):
        items = sorted(obj.items(), key=lambda kv: kv[0].encode('utf-16-be'))
        return '{' + ','.join(
            json.dumps(k, ensure_ascii=False) + ':' + _canon_str(v) for k, v in items) + '}'
    if isinstance(obj, (list, tuple)):
        return '[' + ','.join(_canon_str(v) for v in obj) + ']'
    if obj is True:
        return 'true'
    if obj is False:
        return 'false'
    if obj is None:
        return 'null'
    if isinstance(obj, int):
        return str(obj)
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(obj, float):
        raise ValueError('E-FLOAT-OUT-OF-SCOPE: 判定单元场景不使用浮点'
                         '（ECMAScript Number::toString 序列化未实现，避免跨语言分歧）')
    raise TypeError('E-TYPE-UNSERIALIZABLE: %r' % type(obj))


def canonical_json(obj):
    """DVEF §5 规范化字节：紧凑 UTF-8 无 BOM，键按 UTF-16 码元升序。"""
    return _canon_str(obj).encode('utf-8')


def digest(obj):
    """DVEF §6：'sha256:' + 小写 hex。判定单元字段一律带前缀（样本库才是裸 hex）。"""
    return 'sha256:' + hashlib.sha256(canonical_json(obj)).hexdigest()


# ── 三态/原因码映射 ─────────────────────────────────────────────────

def map_verdict(v):
    if v not in VERDICT_MAP:
        raise ValueError('E-VERDICT-INVALID: %r' % v)
    return VERDICT_MAP[v]


def map_reason(rc):
    if rc not in REASON_MAP:
        raise ValueError('E-REASON-UNMAPPED: %r 未登记映射（封闭枚举，不私加）' % rc)
    return REASON_MAP[rc]


def dvef_output(output_obj, params_obj):
    """reconciler output → §7.1 output（含 §4 硬约束 5：PASS/FAIL 不得出现 reason_code）。"""
    v = output_obj['verdict']
    score = output_obj['score']
    if v == 'INCONCLUSIVE':
        if score != 0:
            raise ValueError('E-INCONCLUSIVE-SCORE')
        if not output_obj.get('reason_code'):
            raise ValueError('E-REASON-REQUIRED')
        out = {'verdict': 'INCONCLUSIVE', 'score': 0,
               'reason_code': map_reason(output_obj['reason_code'])}
    elif v == 'MATCH':
        if score != 0:
            raise ValueError('E-MATCH-SCORE')
        out = {'verdict': 'PASS', 'score': 0}
    else:  # MISMATCH
        if score <= 0:
            raise ValueError('E-MISMATCH-SCORE')
        out = {'verdict': 'FAIL', 'score': score}
    out['rule_id'] = params_obj['rule_id']
    out['rule_version'] = params_obj['rule_version']
    # diagnostics 保留但不进摘要（§7.1 约定）——可观测不进摘要。
    if 'diagnostics' in output_obj:
        out['diagnostics'] = output_obj['diagnostics']
    return out


def _out_digest_src(out):
    return {k: v for k, v in out.items() if k != 'diagnostics'}


# ── 签名（RFC 8032 §5.1.6，复用 ed25519_pure 曲线原语） ─────────────

def _sign(seed, message):
    if len(seed) != 32:
        raise ValueError('seed must be 32 bytes')
    h = ed.H(seed)
    a = ed._clamp(h[:32])
    prefix = h[32:]
    a_pub = ed._encodepoint(ed._scalarmult(ed.B, a))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), 'little') % ed.L
    r_enc = ed._encodepoint(ed._scalarmult(ed.B, r))
    k = int.from_bytes(hashlib.sha512(r_enc + a_pub + message).digest(), 'little') % ed.L
    s = (r + k * a) % ed.L
    return r_enc + s.to_bytes(32, 'little')


def _message(payload_obj):
    """§8：message = DOMAIN || 0x00 || SHA-256(canonical_json(payload))。"""
    return DOMAIN.encode('ascii') + b'\x00' + hashlib.sha256(
        canonical_json(payload_obj)).digest()


def sign_unit(unit, seed):
    """对无签名的单元加 §8 签名（produced_at 等顶层字段进 payload，一并覆盖）。"""
    if 'signature' in unit:
        raise ValueError('E-ALREADY-SIGNED')
    payload = {k: v for k, v in unit.items() if k != 'signature'}
    msg = _message(payload)
    pub = ed.public_key_from_seed(seed)
    sig = _sign(seed, msg)
    unit['signature'] = {
        'alg': 'Ed25519', 'domain': DOMAIN,
        'pubkey': pub.hex(), 'sig': sig.hex(),
        'message_sha256': hashlib.sha256(msg).hexdigest(),  # §8.1：对整条 message
    }
    return unit


def verify_unit_signature(unit):
    """§8 验签 + §8.1 message_sha256 交叉核对。返回 (ok, problems)。"""
    sig = unit.get('signature')
    if not isinstance(sig, dict):
        return False, ['E-SIG-MISSING']
    problems = []
    if sig.get('alg') != 'Ed25519':
        problems.append('E-SIG-ALG')
    if sig.get('domain') != DOMAIN:
        problems.append('E-SIG-DOMAIN')
    payload = {k: v for k, v in unit.items() if k != 'signature'}
    msg = _message(payload)
    if sig.get('message_sha256') != hashlib.sha256(msg).hexdigest():
        problems.append('E-SIG-MESSAGE-SHA')
    try:
        pub = bytes.fromhex(sig.get('pubkey', ''))
        s = bytes.fromhex(sig.get('sig', ''))
    except ValueError:
        problems.append('E-SIG-HEX')
        return False, problems
    if not ed.verify(pub, msg, s):
        problems.append('E-SIG')
    return not problems, problems


# ── 组装：seal() 中间格式 → DVEF-001 v0.4 正式判定单元 ───────────────

def to_dvef_unit(unit, produced_by, produced_at, verdict_id=None, seed=None):
    """unit=reconciler.seal() 产物。produced_at=ISO-8601 UTC（易变值在此，不入 params）。

    §4 硬约束逐条落实：spec 固定 'DVEF-001'；顶层 spec_version=格式版本 '0.4'
    （对照器契约版本留在 params.spec_version，语义不冲突）；三摘要带 'sha256:' 前缀；
    PASS/FAIL 的 output 不出现 reason_code 键。
    assurance_claim 不写——规范缺省视为 SAMPLED，不冒充 FULL_RECOMPUTE。
    """
    out = dvef_output(unit['output'], unit['params'])
    params = unit['params']
    u = {
        'spec': DVEF_SPEC,
        'spec_version': DVEF_SPEC_VERSION,
        'verdict_id': verdict_id or str(uuid.uuid4()),
        'rule_id': params['rule_id'],
        'rule_version': params['rule_version'],
        'inputs': unit['inputs'],
        'inputs_digest': digest(unit['inputs']),
        'params': params,
        'params_digest': digest(params),
        'output': out,
        'output_digest': digest(_out_digest_src(out)),
        'produced_by': produced_by,
        'produced_at': produced_at,
    }
    if seed is not None:
        return sign_unit(u, seed)
    return u


# ── 复算（复算器视角，§11.1 风格） ─────────────────────────────────

_DIGEST_RE = __import__('re').compile(r'^sha256:[0-9a-f]{64}$')


def recompute(unit, scope_registry=None, judge_manifest=None, judge_dir=None):
    """外部复算器流程：结构→摘要格式→摘要重算→§4/§7.1 硬约束→验签→【判分器完整性】→语义重放。

    传 scope_registry 且与 params.scope_registry_digest 同版 → CL2-semantic-dvef
    （从 inputs 重跑 reconcile 并映射回 DVEF 口径比对）；否则诚实降级
    CL1-digest-dvef。与 reconciler.replay 的区别：按 DVEF 正式格式校验。

    2026-12-25 增补（判分器完整性校验）：
      - judge_manifest 非空 → 先验判分器文件 sha256 是否与清单一致（judge_integrity.py）；
        任一不过 ⇒ 复算无效：ok=False，problems 带 E-JUDGE-*，且**不再重跑对照逻辑**
        （不给"用被改过的判分器算出来的结论"盖 CL2 章）。
      - judge_manifest 为空 → 照常做摘要级/语义级校验，但 judge_integrity='unverified'
        诚实标注，不假装校验过。
    """
    problems = []
    judge_integrity = 'unverified'
    if judge_manifest is not None:
        import judge_integrity as _ji
        v = _ji.verify_manifest(judge_manifest, base_dir=judge_dir)
        if not v['ok']:
            judge_integrity = 'failed'
            problems.extend(v['problems'])
        else:
            judge_integrity = 'verified'
    # 1 结构：§4 M 字段与硬约束 4
    for f in ('spec', 'spec_version', 'verdict_id', 'rule_id', 'rule_version',
              'inputs_digest', 'params', 'params_digest', 'output', 'output_digest',
              'produced_by', 'produced_at'):
        if f not in unit:
            problems.append('E-FIELD-MISSING:%s' % f)
    if unit.get('spec') != DVEF_SPEC:
        problems.append('E-SPEC')
    if not unit.get('spec_version') or not unit.get('rule_version'):
        problems.append('E-VERSION-PAIR')

    out = unit.get('output', {})
    inp = unit.get('inputs', {})
    par = unit.get('params', {})

    # 2 摘要格式：带前缀
    for f in ('inputs_digest', 'params_digest', 'output_digest'):
        v = unit.get(f)
        if v is not None and not _DIGEST_RE.match(v):
            problems.append('E-DIGEST-FORMAT:%s' % f)

    # 3 摘要重算
    if 'inputs' in unit and digest(inp) != unit.get('inputs_digest'):
        problems.append('E-INPUTS-DIGEST')
    if 'params' in unit and digest(par) != unit.get('params_digest'):
        problems.append('E-PARAMS-DIGEST')
    if 'output' in unit and digest(_out_digest_src(out)) != unit.get('output_digest'):
        problems.append('E-OUTPUT-DIGEST')

    # 4 §7.1/§7.1.1：三态 + reason_code 规则
    dv = out.get('verdict')
    if dv not in DVEF_VERDICTS:
        problems.append('E-VERDICT-INVALID')
    else:
        if dv == 'INCONCLUSIVE':
            if out.get('score') != 0:
                problems.append('E-INCONCLUSIVE-SCORE')
            if out.get('reason_code') not in DVEF_REASONS:
                problems.append('E-REASON-INVALID')
        else:
            if 'reason_code' in out:  # 不得出现，连 null 都不行（§4.5）
                problems.append('E-REASON-FORBIDDEN')
            if dv == 'PASS' and out.get('score') != 0:
                problems.append('E-PASS-SCORE')
            if dv == 'FAIL' and not out.get('score') > 0:
                problems.append('E-FAIL-SCORE')
        if out.get('rule_id') != unit.get('rule_id') or \
           out.get('rule_version') != unit.get('rule_version'):
            problems.append('E-OUTPUT-RULE-ID-MISMATCH')

    # 5 验签（§8/§8.1）
    if 'signature' in unit:
        ok, sig_problems = verify_unit_signature(unit)
        if not ok:
            problems.extend(sig_problems)

    level = 'CL1-digest-dvef'
    if judge_integrity == 'failed':
        return {'ok': False, 'problems': problems, 'level': level,
                'judge_integrity': 'failed',
                'note': '判分器完整性校验失败：复算无效，未重跑对照逻辑'}
    if scope_registry is None:
        return {'ok': not problems, 'problems': problems, 'level': level,
                'judge_integrity': judge_integrity,
                'note': '未提供 scope_registry：DVEF 格式级校验，未重跑对照逻辑'}

    # 6 语义重放（CL2）：注册表同版 → 从 inputs 重跑 reconcile → 映射比对
    want = par.get('scope_registry_digest')
    if want and chain.digest(scope_registry) != want:
        problems.append('E-SCOPE-REGISTRY-DIGEST')
    try:
        _i, _p, rec_out = reconciler.reconcile(
            inp.get('claims', []), inp.get('executions', []), scope_registry)
        rec_out_d = dvef_output(rec_out, _p)
        rec_core = {k: rec_out_d.get(k) for k in ('verdict', 'score', 'reason_code')}
        orig_core = {k: out.get(k) for k in ('verdict', 'score', 'reason_code')}
        # 口径注意：PASS/FAIL 不带 reason_code 键（§4.5），用 .get(None) 对齐比较
        if rec_core != orig_core:
            problems.append('E-SEMANTIC-MISMATCH')
        level = 'CL2-semantic-dvef'
    except _ERROR as e:
        problems.append('E-REPLAY-ERROR:%s' % type(e).__name__)

    return {'ok': not problems, 'problems': problems, 'level': level,
            'judge_integrity': judge_integrity,
            'note': '已按 DVEF 格式校验并从 inputs 重跑对照逻辑'
                    + ('' if judge_integrity == 'verified'
                       else '（判分器完整性未校验：judge_manifest 未提供，结论不等于判分器可信）')}
