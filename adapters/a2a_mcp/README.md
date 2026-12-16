# anima-blackbox · A2A / MCP 适配器

> **承诺边界（先读这一行）**：本适配器**只承诺「凡是经过 A2A/MCP 协议出口的行为，都能被记录和判定」**，**不承诺**记录了 Agent 的全部行为。
> A2A/MCP 网络里大量行为发生在协议消息之外（本机文件操作、子进程调用、模型内部推理）——那些不在本适配器的覆盖范围内。

把 A2A / MCP 的协议事件，转换成 `anima-blackbox` 已经能消费的**双账事件**（A 账声明 / B 账执行），使「主体声称的」与「实际发生的」之间的差额，变成一件**可由外部第三方重放判定**的事。

纯 Python 标准库，零依赖，零协议侵入。MIT 许可。

[English](README_EN.md) · [黑匣子主仓库](https://github.com/deanhan2026-lang/anima-blackbox)

---

## 三十秒跑完

```bash
git clone https://github.com/deanhan2026-lang/anima-blackbox.git && cd anima-blackbox
python3 -X utf8 adapters/a2a_mcp/selftest.py   # 40/40 PASS
python3 -X utf8 adapters/a2a_mcp/demo.py       # 最小可用示例
```

`demo.py` 会依次演示：A2A 事件 → 摘要化声明 → 双账落链 → 链校验 → 可复算判定（MATCH）→ 故意「说了没做」→ 判定器精确检出该差额。

---

## 它做什么、不做什么

| | |
|---|---|
| ✅ **做** | 把 A2A `message` / MCP `tools/call` 转成双账事件；参数只留摘要不落原文；产出可重放的三态判定（`MATCH` / `MISMATCH` / `INCONCLUSIVE`） |
| ✅ **做** | 作为**独立中间件**存在：不改协议消息结构，不要求协议方接受任何提案 |
| ❌ **不做** | 不定义新的记录格式（那已经有成熟规范占位，见下） |
| ❌ **不做** | 不修改 A2A / MCP 的消息结构或调用方式 |
| ❌ **不做** | 不承诺全量覆盖 Agent 行为（承诺边界见文首） |
| ❌ **不做** | 不替被审计方写记录（那是记录方的事，本适配器是记录方的**实现**，判定仍在第三方） |

---

## 为什么不自己定义记录格式

外部已有多份成熟规范占位，记录格式层面**再定义第四种是重复建设**：

| 规范 | 状态 | 解决什么 |
|---|---|---|
| [Tamper-Evident Audit Record Contract](https://github.com/notboatanchor/audit-record-contract) v1.0.0（MCP SEP-3004 血统） | **Stable**，canonical form `audit-record-contract/1`，30 条一致性向量 | 记录长什么样、怎么防篡改 |
| [`draft-gilda-audit-agent-audit-record`](https://datatracker.ietf.org/doc/draft-gilda-audit-agent-audit-record/)（IETF AUDIT BoF） | Active，-04 | 授权决策的审计记录（含 `decision.reported` vs `effect.observed` 的 agreement 三态） |
| [`draft-sharif-agent-audit-trail`](https://datatracker.ietf.org/doc/draft-sharif-agent-audit-trail/)（AAT） | Active，-11 | 操作级结构化日志（JSONL + hash chain），含「Recording Independence」专章 |

本适配器走**引用而非替换**路线：产出的是黑匣子双账事件，不声称自己是又一个记录格式。

---

## 那它补的是哪一格

上面三份规范解决的是：**记录长什么样 / 记录能不能防篡改**。

它们**都不解决**这一格：

> **主体「声称」的 vs「实际发生的」，差额是多少 —— 而且判定方不在被记录方内部。**

- Gilda 草案有 `agreement` 三态，但那是**授权决策**场景下的自比对，且记录由**被审计方自己**产出
- SEP-3004 §2.9 明确留了口子：它定义 *record* 与 *construction*，**不定义「哪些事件必须被记录」**
- Gilda 草案 §4.7 同样列了 open item：**"no protocol for collection or retrieval"**

黑匣子的独有价值是**三方分离**：

```
      记录方                    被记录方                  判定方
   （协议中间件）               （Agent 本体）           （外部重放器）
        │                          │                        │
        ├──── 写 A 账（声明）───────┼──────────────►          │
        │                          │                        │
        ├──── 写 B 账（执行）───────┼──────────────►          │
        │                          │                        │
        │                          │        ◄── 重放判定 ────┘
        │                          │      MATCH/MISMATCH/
        │                          │      INCONCLUSIVE
```

A 账由被审计主体写（弱：append-only + 链 + 外部锚定）；B 账由独立伴生进程写（强：主体无写权限）；判定由第三方做。

**本适配器是「记录方」这一侧的实现。**

---

## 三层语义分层（重要，别用错）

黑匣子的判定分三层，适配器**不得改写**这个分层：

| 情况 | 判定 | 含义 |
|---|---|---|
| 整本账缺失 | `INCONCLUSIVE` / `E-MISSING-LEDGER` | **证据不足**，不许说成「说了没做」 |
| scope 不可核 | `INCONCLUSIVE` / `E-SCOPE-UNRESOLVABLE` | 授权边界无法核实，判不了 |
| 两本账都在，某笔对不上 | `MISMATCH` | `SAID_NOT_DONE` / `DONE_NOT_SAID` / `PARAM_OUT_OF_SCOPE` |

**证据不足 ≠ 已证明有差额。** 这是适配器自测第 5b 组专门锁住的语义。

---

## 怎么用

```python
import sys; sys.path.insert(0, 'adapters/a2a_mcp')
import adapter

scope_registry = {'mcp:fs': {'authority_level': 'reference'}}

# 关联主体：A/B 账必须传同一份，否则对不上号
subject = {'tool': 'write_file', 'arguments': {'path': '/reports/q3.csv'}}

# A 账：Agent 声称要调用
adapter.append_claim(ledger_dir, adapter.from_mcp_tool_call(
    tool_name='write_file', arguments={'path': '/reports/q3.csv'},
    scope_ref='mcp:fs', authority_level='reference', subject=subject))

# B 账：伴生进程观察到的实际执行
adapter.append_action(ledger_dir, adapter.from_mcp_tool_result(
    tool_name='write_file', result={'path': '/reports/q3.csv'},
    scope_ref='mcp:fs', authority_level='reference',
    outcome='allowed', subject=subject))

# 判定：第三方可重放
_, params, out = adapter.verdict_now(ledger_dir, scope_registry)
print(out['verdict'])   # MATCH / MISMATCH / INCONCLUSIVE
```

### 关联摘要口径（关键）

`content_digest` **只**由 `(protocol, action_key, subject)` 三元组决定。

**刻意不含**：`agent_id` / `authority_level` / `outcome` / `occurred_at` / `claimed` / `observed`。

原因：这些字段在 A 账与 B 账之间天然不同（声明是 `reference`、执行可能是 `authorize`；声明没有 outcome、执行有 outcome）。若进摘要，两边永远对不上，`SAID_NOT_DONE` 与 `DONE_NOT_SAID` 会淹没真正的内容差额，判定器就废了。

角色内容（`claimed` / `observed`）不进摘要，但落在事件上，供判定方对比与诊断。

### 授权等级词表

`reconciler._level_rank` 只认两个值：

| 词 | rank | 含义 |
|---|---|---|
| `reference` | 0 | 只读参考 |
| `authorize` | 1 | 授权写入 |

其余值一律返回 `-1`（不参与比较）。**scope 允许 `reference` 而实际用了 `authorize` → 检出 `PARAM_OUT_OF_SCOPE`。**

---

## 降敏：参数只留摘要

`summarize_params()` 把工具参数压成：

```python
{'sha256': '<hex>', 'keys': ['mode', 'path'], 'size': 42, 'truncated': False}
```

**不含参数原文。** 这是对外提案与合规语境下的关键降敏动作：判定「参数是否越界」靠的是 scope allowlist + 内容摘要的映射，不是拿到原始参数。

A2A 的 `message.parts` 同样压成 `[{kind, sha256, size}]`，原文不落盘。

---

## 目录

```
adapters/a2a_mcp/
├── adapter.py         # 核心转换层（纯标准库）
├── selftest.py        # 40/40 自测，含 7 组反向测试
├── verify_claims.py   # 对外宣称核验闸门（12/12）
├── verdict_level_vectors.py  # 判定级向量（9 条）+ 条件移除探针（8/8）
├── demo.py            # 最小可用示例
└── README.md
```

### 判定级向量（verdict-level vectors）

`verdict_level_vectors.py` 覆盖三态判定本身的边界，不是 join 键、也不是"判定存在"。
它测的是**一个 checker 读不读得对**的两条方向：

- 每一类具名差额（说了没做 / 做了没说 / 参数越界 / 后果不符）必须产出**该类**的 MISMATCH，
  差额的 subtype 一起钉住，不只看 verdict 字符串；
- 缺账必须产出 INCONCLUSIVE 且**绝不能**是 MISMATCH——缺账是关于证据的陈述，
  报成 MISMATCH 就是对被审计方的误指控。

```bash
python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py            # 9/9 + seal 9/9
python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py --mutate   # 条件移除探针 8/8
python3 -X utf8 adapters/a2a_mcp/verdict_level_vectors.py --emit     # 写出 JSON 向量
```

向量文件在 `vectors/verdict-level/{pass,fail}/`，每个 JSON 自带 ledger 事件、期望值与实测值，
外部第三方无需读本仓库代码即可按文件复算。

### 对外宣称核验闸门

`verify_claims.py` 是纪律闸门：**任何要写进对外材料（BoF 邮件、issue 评论、README、演讲）的能力主张，都必须在这里有对应的 PASS。跑不过 = 不能说。**

```bash
python3 -X utf8 adapters/a2a_mcp/verify_claims.py
```

当前 12 项主张全部实测通过：

| 主张 | 实测依据 |
|---|---|
| 两账写入分离，A 账写入者不能写 B 账 | `E-PERM-DENIED: A_WRITER 无权写execution账` |
| 第三方可从两账字节独立重放出判定 | `verdict=MISMATCH score=1` |
| 缺失账判 INCONCLUSIVE（不伪装成 MISMATCH） | `reason=E-MISSING-LEDGER` |
| 单边账判 INCONCLUSIVE | `verdict=INCONCLUSIVE` |
| 参数越界必须检出 | `gaps=['PARAM_OUT_OF_SCOPE']` |
| 适配器不改协议消息结构、无协议/网络依赖 | 源码扫描无 `a2a`/`mcp`/`requests`/`socket` 导入 |
| 参数与 A2A parts 只留摘要，原文不落盘 | 原文串不出现在事件 JSON 中 |
| 适配器自测全绿 | `40 PASS / 0 FAIL` |
| **边界诚实：进程级隔离，非 OS 账号级** | 源码确认隔离靠进程内 token 校验，未用 `chmod`/`uid` 等 OS 权限机制 |
| 跨账关联不受两侧序列化差异影响 | `跨账关联向量：11 PASS / 0 FAIL` |
| 判定单元绑定注册表版本：换版即换摘要 | `verdict MISMATCH vs MATCH；params_digest 随注册表版本变化` |
| CL2 真语义重放：伪造自洽 MATCH 必被检出 | `CL1 诚实放过自洽伪造；CL2 以 E-SEMANTIC-MISMATCH 检出` |

最后一项是**刻意写进核验的**：我们对外说话时必须同时声明这条边界。夸大隔离强度会自毁信任，而信任是本项目的唯一资产。

---
## 状态

**参考实现（reference implementation）**，非生产级系统。不接真实执行链路，不含系统账号隔离，不含传输层绑定（只吃已解出的协议字段）。

## 许可

MIT。
