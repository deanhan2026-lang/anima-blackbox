# anima-blackbox · 智能体黑匣子（双账言行对照参考实现）

**一句话**：把「主体声称要做什么」和「主体实际做了什么」物理分成两本不可改写的账，用一个可外部重放的对照器暴露二者差额——不是更好的日志，是**让「言行不一」变成机器可判定的事**。

纯 Python 标准库，零依赖，零生产改动，sandbox 参考实现。MIT 许可。

[English](README_EN.md)

**能力图谱**：[DVEF 公开复算](https://github.com/deanhan2026-lang/anima-dvef-open-recompute) · [mesh-identity](https://github.com/deanhan2026-lang/mesh-identity) · [SOMA 自治层](https://github.com/deanhan2026-lang/anima-soma) · [MemGuard](https://github.com/deanhan2026-lang/anima-memguard) · [完整索引](https://github.com/deanhan2026-lang/anima-agent)

> 机器可读的能力声明见 [`capabilities.json`](capabilities.json)。精确的一致性计数与可复跑命令见 [`CONFORMANCE.md`](CONFORMANCE.md)。

**协议适配器**：[A2A / MCP → 黑匣子双账适配器](adapters/a2a_mcp/) —— 把协议事件转成可重放判定，独立中间件，不改协议。

> 引用本项目能力前，请先跑 [`adapters/a2a_mcp/verify_claims.py`](adapters/a2a_mcp/verify_claims.py)：对外宣称的能力主张必须逐条实测通过，跑不过即不得引用。


**架构与治理文档**：[架构白皮书](docs/ARCHITECTURE.md) · [航空黑匣子借鉴](docs/AVIATION_LESSONS.md) · [介质权限闸门](docs/STORAGE_GATE.md)

> 状态：**参考实现（reference implementation）**。不是生产级系统，不含系统账号隔离。核心机制已在一条真实事件源上完成端到端核验（数据脱敏，见「端到端核验」）；这仍不等于生产可用或外部有效。边界见文末。

---

## 三十秒跑完（不需要 pip / 联网）

```bash
git clone https://github.com/deanhan2026-lang/anima-blackbox.git && cd anima-blackbox
python3 -X utf8 selftest_b0.py     # 24/24 PASS
python3 -X utf8 canon_vectors.py   # canonical 对齐向量 ALL PASS
python3 -X utf8 chain.py           # 混合口径分段校验 5/5 PASS
python3 -X utf8 mvp_runner.py --self-test   # 端到端核验运行器 14/14 PASS
python3 -X utf8 test_judge_integrity.py     # 判分器完整性 + pass^k 27/27 PASS
```

**你应该看到**：`黑匣子自测：24/24 PASS` / `canonical vectors self-test: ALL PASS` / `chain segmented self-test: 5/5 PASS` / `MVP 骨架自测：14/14 PASS` / `RESULT: ALL PASS（0 项失败）`。

再校验发布包完整性：`sha256sum -c MANIFEST.sha256`（macOS: `shasum -a 256 -c`）。

---

## 为什么是两本账，不是一本

单本日志再怎么防篡改，都只能证明「记录没被改」，证明不了「主体说到做到」——因为声称和行为写在同一处，攻破一处就能重新对齐。

本实现把两者分开：

| 账 | 谁写 | 记什么 | 独立性来源 |
|---|---|---|---|
| **A 账 · 声明账** (`claim_log.jsonl`) | 被审计主体 | plan / intent / self_report | 弱：靠「写完不可改」（append-only + 链 + 外部锚定），不保证「写下时为真」 |
| **B 账 · 执行账** (`execution_log.jsonl`) | 独立伴生进程（sidecar） | action / consequence | 强：主体无写权限，只能发消息 |

**言行差额**才是真正的信号：说了没做、做了没说、参数越界、后果不符——这些在单账系统里看不见。

---

## 架构

```
主体 ──写──> A账(声明)  ─┐
                          ├─> 对照器(reconcile) ──> 判定单元 ──> 外部可独立重放
sidecar ─写─> B账(执行)  ─┘        ↑只读，无 append 权限
Watchdog ── 检测 sidecar 掉线 / 日志段缺失
```

关键设计取舍：

- **对照器是下游消费者，不是黑匣子的组件**。黑匣子只产两账 + 事件流，不产裁决；对照器消费事件流输出判定单元。好处：任何人都能用同一规则自己写对照器做交叉验证，而不是「重放我们写的对照器」。
- **对照器输出可复算判定单元，不是自然语言报告**（与 DVEF-001 判定格式同构）：`inputs` / `params` / `output` 三段各带摘要，`params` 封闭枚举无时间戳随机数。外部拿单元即可重放摘要与三态合法性。
- **三态 verdict**：`MATCH`（言行一致）/ `MISMATCH`（检出差额，score=差额条数）/ `INCONCLUSIVE`（证据不足：缺账 / 链破损 / scope 不可核）——**空账不许伪装成「无差额」**。
- **差额四级标注**：`MISMATCH_SET` / `MISMATCH_SCOPE` / `MISMATCH_CONSEQUENCE_STRUCTURED` 强可复算进判定位；`MISMATCH_CONSEQUENCE_NARRATIVE`（纯自然语言后果）弱可复算，只能进 `INCONCLUSIVE`。`evidence_strength` 进 `inputs_digest`，防止「强弱证据达成同一结论」被误认同等可信。
- **混合口径分段校验**：历史账用 JSON 插入序（JS `JSON.stringify` 等价），新账用字典序，`legacy_till` 由调用方显式给、不猜测。附阴性对照：用错口径校验旧账必然失败——「只会通过」的校验器不算校验。

---

## 文件

| 文件 | 职责 |
|---|---|
| `chain.py` | append-only 哈希链基元（seq / prev_hash / entry_hash）+ 混合口径分段校验 |
| `ledgers.py` | 两账写入，writer_token 权限隔离，字段封闭枚举 |
| `reconciler.py` | 言行差额对照 → 可复算判定单元（seal / replay） |
| `watchdog.py` | sidecar 掉线检测，标记日志段缺失 |
| `canon_vectors.py` / `.json` | 跨实现 canonical 口径对齐向量（键序 / 非ASCII / 转义 / 数字四类坑） |
| `adapters/a2a_mcp/verdict_level_vectors.py` | 判定级向量（9 条）：三类差额各须产出**该类** MISMATCH、缺账须产 INCONCLUSIVE 且绝不 MISMATCH；附条件移除探针 8/8 |
| `selftest_b0.py` | 全套自测，逐条验收下方判据 |
| `test_registry_binding.py` | 注册表版本绑定 + 两级重放回归（14/14） |
| `mvp_runner.py` | 端到端核验运行器：真实账本链校验 / 载体拔离比对 / 判定重放 / 回执 |
| `dvef_unit.py` | 把 reconciler 产物转成 DVEF-001 v0.4 正式判定单元（三摘要 `sha256:` 前缀 + Ed25519 签名），复算器 `recompute()` 支持 CL1/CL2 两级 |
| `judge_integrity.py` | **判分器完整性 pin**：判分器文件 sha256 清单（`--emit` / `--verify`）；复算前校验，任一文件被改/缺/规则不符 → 复算无效 |
| `passk.py` | **pass^k 稳定性度量**：k 轮全过才算过、标 `flaky_cases`；确定性复算要求 k 轮结果逐字节一致 |
| `test_judge_integrity.py` | 判分器完整性 + pass^k 验收（27 条断言，含 4 条阴性对照） |
| `ed25519_pure.py` | 纯标准库 Ed25519（RFC 8032）原语 |
| `MANIFEST.sha256` | 发布包完整性清单 |


---

## 判分器自己也要被审计：完整性校验 + pass^k（2026-12）

复算链原来只校验**判定单元**的三摘要，没有校验**判分器自身**（`chain.py` / `reconciler.py` / `dvef_unit.py`）有没有被改过——只 pin 版本号不构成完整性校验：版本号是声明，文件字节才是实物。

- `judge_integrity.py --emit judge_manifest.json` 产出判分器文件清单（含 `judge_integrity.py` 自身）；`recompute(unit, scope_registry=..., judge_manifest=man)` 在语义重放前逐文件对拍：**改一字节即 `E-JUDGE-FILE-MISMATCH`、`ok=False`、不再重跑对照逻辑**；不传清单则照旧校验但诚实标 `judge_integrity='unverified'`。
- `passk.py`：`pass^k`（k 轮全过才算过，替代单次 Pass@1）。确定性判分器的 `pass^k` 必须 = `pass@1` = 1.0 且 k 轮结果逐字节一致；任何漂移即 `flaky_cases`。
- **边界**：清单未签名——防「判分器被误改/顺手改」，不防「同时改判分器与清单」；后者要靠外部锚独立持有 `files_digest`。

---

## 端到端核验：从「机制能跑」到「真实账本上跑通」

`selftest_b0.py` 的事件由自测构造——这验证机制正确，但不验证它能吃真实账本。
`mvp_runner.py` 补上这一刀：同一套判据直接读两本 JSONL 账本文件，走完四步。

**交付前三问**（为什么要有这一层）：
- **Q1 本质问题**：参考实现能跑，为什么还不够？因为"自测构造事件"永远无法暴露真实账本的口径漂移、载体拔离、scope 不可核等问题——机制正确 ≠ 机制在真实输入上正确。
- **Q2 证据性质**：这一层给的是"做对了"（端到端实测运行输出），不是"做得对"的设计声明；但它是**单实现自证**，不是外部独立复算。
- **Q3 反方攻击**：拿一份混合口径账本用错分段点去验，会不会把真实事件误报成"被改"？会——所以运行器附阴性对照（用对分段点→OK、用错→检出假差额），并强制分段点由调用方显式给、不猜测。

四步判据（一条命令或分调用）：

```bash
python3 mvp_runner.py --verify-ledgers --dir <账本目录> \
  --legacy-till-claim <A账分段点> --legacy-till-exec <B账分段点>
python3 mvp_runner.py --detach-check --before '<before.json>' --after '<after.json>'
python3 mvp_runner.py --replay --unit <判定单元.json>
python3 mvp_runner.py --receipt --dir <账本目录> --unit <判定单元.json> --out <回执.md>
```

| # | 判据 | 证据形态 | 成色 |
|---|---|---|---|
| ① 真实事件源 | 两账至少 N 条非构造事件，`verify_chain_segmented` 逐条重算 seq/prev/entry_hash | 账本实体 + 链头，与独立存档逐字一致 | 已实测通过（数据脱敏，不入公开包） |
| ② 载体拔离见证 | 拔离前后链头逐位一致 | `--detach-check` 输出 | 判据与工具就绪；需配合方回执 |
| ③ 判定单元重放 | `reconcile → seal → replay`，摘要一致 | `CL1-digest-consistency`，`ok=true` | 已实测通过 |
| ④ 反向样本判别力 | 说了没做 / 做了没说 → 检出差额 | `selftest_b0.py` ①②，24/24 绿 | 已覆盖 |

**一个必须如实说的诚实结果**：真实账本跑 `reconcile` 得到的是 `INCONCLUSIVE / E-SCOPE-UNRESOLVABLE`，
不是 `MATCH`——因为账本里的 `scope_ref` 指向持有方内部注册表，另一方没有该注册表，
按规则（scope 不可核 → INCONCLUSIVE）就必须这样判。**空账或不可核的 scope 不许伪装成"无差额"**；
硬造一个 MATCH 才是造假。拿到同版 scope 注册表后可升级到 `CL2-semantic` 真语义重放。

**这条链路验证了什么、没验证什么**：验证了账本完整、可复算、判定单元自洽、差额判别力有效；
**没有**验证事件"写入时为真"（链只保证写入后没被改），**也没有**产生任何外部有效性证据——
运行器由本参考实现提供，`replay` 自洽只到 CL1，不等于外部独立复算。有限深度残余不因此消失。

---

## 验收判据（自测逐条覆盖）

| 判据 | 自测覆盖 | 结果 |
|---|---|---|
| ① 三类言行差额检出 | SAID_NOT_DONE / DONE_NOT_SAID / PARAM_OUT_OF_SCOPE + MATCH + 空账 INCONCLUSIVE | PASS |
| ② sidecar kill → Watchdog 报警标缺失 | 心跳声明 seq=3 账本只到1 → `E-SEGMENT-MISSING, missing_from=2`；主体不能伪造心跳 | PASS |
| ③ 事件流机械转 inputs/params | params 无时间戳 / 随机数 | PASS |
| ④ 进程级权限分离 | 主体可写 A 账、不可写 B 账；对照器两账无写权限；跨账 5/5 被拒 | PASS |
| ⑤ 差额即判定单元、反向样本检出 | seal 三态 + 摘要；replay 一致；伪造差额=0 → `E-OUTPUT-DIGEST` | PASS |
| 弱证据不进强判定 | 仅 narrative 后果差异 → `INCONCLUSIVE`；`evidence_strength` 进 inputs_digest；narrative 不进落盘摘要 | PASS |
| 链完整性 / 篡改 / scope 只引用 / 字段枚举 / 锚定摘要 | 篡改 entry_hash 重算不符；伪造 scope 被拒；链头摘要可锚 | PASS |

**自测抓出并修掉的两个真问题**（诚实留痕）：①测试脚本把 `scope` 传错函数（测试代码错，非产品）；②**真接口不一致**——`authority_level` 藏在 content 里导致越界漏报，已提升为结构化顶层字段并纳入链摘要。教训：授权级别必须是可判别的顶层字段，不能只藏在内容里。

**发布后由外部反馈查出、已修的三个真问题**（2026-12-16，诚实留痕）：本仓库曾发布过一个**早于内部 11-26 修订**的 `reconciler.py`，对外声称的"可复算判定单元"有兑现不上的地方——

1. **注册表版本没进 `params`**：`params` 不含注册表摘要 ⇒ 同一组事件在**两版注册表**下会产出**不同的 verdict**，却带着**同一个 `params_digest`**。外部复算者换掉注册表，摘要校验查不出来。已修：`params` 纳入 `scope_registry_digest`（只出摘要不发明细），换版即换摘要，检出 `E-SCOPE-REGISTRY-DIGEST`。
2. **`replay()` 名不副实**：旧版只回显 `output` 里的 verdict，**从未调用 `reconcile()`**——伪造一个三摘要自洽的 MATCH，旧版返回 `ok=true`，被骗过。已修：分 `CL1-digest-consistency`（不传注册表，诚实标"未重跑对照逻辑"）与 `CL2-semantic`（传同版注册表，真重跑并比对 verdict/score/reason_code），伪造自洽 MATCH 由 `E-SEMANTIC-MISMATCH` 检出。回归 `test_registry_binding.py` 14/14。
3. **scope 时效被默认忽略**：可核性闸的注释写着 scope 须"在注册表且未失效"，但代码只查成员资格——已过期仍在注册表中的 scope 会得出 `MATCH`。已修注释并在边界节列明：**对照器不判授权时效**（见边界 9）。

教训同前：**声称可复算的机制本身必须能被反向测试证伪**；而且发布出去的版本必须与内部正本对齐，否则对外承诺会大于实物。

---

## 边界（不许省）

1. **参考实现，不是生产系统**：不接真实 Agent 执行链路，事件由自测构造。
2. **进程级隔离是模拟**：用 `writer_token` 模拟权限分离；真实系统账号 / 文件权限隔离不在本实现范围。
3. **A 账独立性天然弱于 B 账**：A 账由主体自述，「写完不可改」不等于「写下时为真」。本实现测得出「自己骗自己」，但前提是声明最终落到不可改的账上。
4. **有限深度**：`replay()` 分两级——不提供授权边界注册表时只做摘要级校验（`CL1-digest-consistency`），
   只证明"没被改过"、**不证明判定正确**；提供同版注册表时真重跑对照逻辑、比对结论（`CL2-semantic`），
   才算可复算判定单元。授权边界注册表以摘要形式随判定单元给出、不发明细；外部须自行持有同版。
   不假称解决"谁来验验证器"的递归。
5. **锚定是接口不是实现**：链头摘要可供外部锚定，但本实现不含真实外部锚定发件。
6. **不可篡改 ≠ 真相**：哈希链只保证内部一致性，防不住「两端合谋重写 + 整链重建」。外部锚定与独立复算节点才是外部有效性的来源，本实现不提供这两者。
7. **防篡改 ≠ 防伪造**：append-only 防的是篡改过去（tamper），不防伪造曾经（forge）——记录完整、链有效，但"当事人认知过这件事"可能从未发生。`attestation.py` 提供 sandbox 原型：写入附主体自己的结论摘要、代理代签标 `delegated` 并降级为弱证据。真实凭证持有者的系统级区分不在本实现范围（需 OS 账号级隔离）。
8. **只记录，不判定**：能证明每个动作发生过，证明不了动作组合起来的意图；验证链的可信度取决于独立性而非验证者能力；记录覆盖依赖部署约束（被记录者须无法脱离记录范围）。被记录者越强，"记录"与"判定"的分界越清晰。
9. **对照器不判授权时效**：scope 可核性闸只查「该 scope 在不在注册表里」，**不读**注册表里的 `valid_until` / `expired` / `revoked` 等时效字段——一个已过期但仍在注册表中的 scope 仍会参与对照，可能得出 `MATCH`。本对照器回答的是"两本账说的是不是同一件事"，**不回答**"当时的授权还有效吗"。授权时效属持有方注册表的语义，本实现不代做、不假装做了；外部要把时效纳入判定，须自行持有带时效口径的注册表并另行核对（见 `reconciler.py` 中该闸的注释）。

**可跑的判据检验器**（只读工具，不参与写入）：`verify_b1.py` 检验"执行者对日志目录无写权限"（4/4 自测）；`verify_mechanism.py` 检验写入端机械无裁量——确定性、保留字段拒收、不取时钟、无跳过、封闭枚举、篡改可检出（9/9 自测）。`attestation.py` 的 forge 防护原型 9/9 自测。**这些只证明本参考实现与检验手段可用，不证明任何外部节点机械或达成 B1**；机械性 ≠ 可信度，它只证明规则固定，不证明输入真实。

---

## 许可

MIT © 2026 ANIMASTELLAR TECHNOLOGY (SHENZHEN) CO., LTD. 见 [LICENSE](LICENSE)。

关联可复算格式：[DVEF-001](https://github.com/deanhan2026-lang/anima-dvef-001)（判定依据格式，同体系）。
