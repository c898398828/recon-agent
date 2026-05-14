# 内部对账 Agent — 设计文档（MVP）

| 项 | 内容 |
|---|---|
| 文档日期 | 2026-05-14 |
| 状态 | 草稿，待用户复审 |
| 范围 | PRD 1（内部对账 Agent）MVP：流程骨架 + 最小对话皮 |
| 关联 PRD | `PRD需求文档.md` 第一份 |
| 参考来源 | Claude Code 反编译版（`claude-code-main`，TS）借鉴架构思路 |

---

## 0. 关键决策摘要

经五轮澄清确定的边界：

1. **核心定位**：混合架构 — 流程为骨（确定性 LangGraph）+ 对话为皮（CC 风格 query loop）
2. **场景**：聚焦 PRD 1 内部对账，PRD 2 发票场景留待后续
3. **MVP 范围**：F1 数据接入（最小）+ F3 匹配 + F4 归因 + 对话式复核 CLI 替代 F5 UI；不做 F2 映射表管理 UI 和 F6 报告渲染
4. **运行形态**：Web 后端服务 + API（FastAPI + WebSocket）；前端延后
5. **数据源**：MVP 用 CSV/Mock 重放，不接真实 Kafka/ERP

不做（Out of Scope）：

- 全套 F1.1–F1.4 真实数据源接入
- F2 映射表的版本化审批 UI
- F5 Web 复核台前端
- F6.3 PDF/Excel 报告渲染
- PRD 2 发票场景及 OCR/税局验真
- 多租户 / 多法人主体

---

## 1. 整体架构与模块边界

### 1.1 顶层组件

```
┌────────────────────────────────────────────────────────────────┐
│                      recon-agent (Web Service)                  │
├──────────────────────┬───────────────────────┬─────────────────┤
│  recon_pipeline      │  agent_service        │  shared         │
│  ── 流程层 ──        │  ── 对话层 ──         │  ── 共享 ──     │
│  • LangGraph 状态机  │  • FastAPI app        │  • DB models    │
│  • 5 个节点          │  • WebSocket / SSE    │  • LLM client   │
│  • Polars 匹配引擎   │  • Tool registry      │  • Audit logger │
│  • LLM 仅做归因解释  │  • Query loop (CC)    │  • Config       │
│  • Checkpoint        │  • Permission engine  │  • Mock loader  │
├──────────────────────┴───────────────────────┴─────────────────┤
│              PostgreSQL + pgvector (共享存储)                   │
│   biz_event │ fin_entry │ recon_result │ recon_batch │          │
│   audit_log │ map_rules │ diff_history                          │
└────────────────────────────────────────────────────────────────┘
```

### 1.2 模块责任

| 模块 | 职责 | 边界（不做什么） |
|---|---|---|
| `recon_pipeline` | 读数据 → 聚合 → 匹配 → 归因 → 写库 | 不与人交互；由 API/cron 触发 |
| `agent_service` | 接 WebSocket、跑 query loop、调用工具操作已有对账结果 | 不直接做匹配；只能通过工具触发 pipeline |
| `shared` | DB ORM、LLM 客户端、审计 logger、配置 | 不含业务逻辑 |

### 1.3 强制调用边界

- **LLM 永远不能直接调用流程层主匹配函数**。要重跑只能通过 `trigger_rerun` 工具，且该工具走权限审批。
- **agent_service 对原始 `biz_event` / `fin_entry` 是只读**。由 PostgreSQL role 强制（`agent_role` 没有 INSERT/UPDATE 权限）。
- 这两条是 PRD F4.3、F5.4 硬约束的工程化兜底。

### 1.4 从 Claude Code 借鉴的具体清单

| CC 源文件 | 移植到 | 缩水/改动 |
|---|---|---|
| `src/Tool.ts` 的 `Tool` interface | `agent_service/tool.py` | 去掉 Ink/React 渲染层，保留 `name`/`description`/`input_schema`/`call` 四要素 |
| `src/query.ts` 主 turn loop（1732 行） | `agent_service/query_loop.py`（~300 行） | 去掉压缩、MCP、子代理；保留 streaming + tool_use 循环 + tool_result 注入 |
| `src/types/permissions.ts` `PermissionResult` | `agent_service/permissions.py` | 保留 `allow/deny/ask` 三态；规则维度从 5 维降到 2 维 |
| `src/context.ts` 的上下文构造 | `agent_service/context.py` | 注入当前对账批次 ID、最近差异统计、用户角色 |
| `src/QueryEngine.ts` 的 attribution + trace | `shared/audit.py` | `trace_id` 串起 pipeline 跑批 → LLM 调用 → 工具执行的全链路 |

---

## 2. 流程层（recon_pipeline）

### 2.1 LangGraph 状态机

5 个固定节点，无分支跳跃（PRD 8："状态固定：接入→聚合→匹配→归因→复核"）：

```
[load] ── [aggregate] ── [match] ── [classify] ── [persist] ── END
   │           │            │           │            │
   └── fail ───┴── fail ────┴── fail ───┴── fail ────┴── error_sink
                                                        (audit + notify)
```

### 2.2 State 对象（不可变流转）

```python
@dataclass(frozen=True)
class ReconState:
    batch_id: str            # 跑批 ID,全链路 trace_id
    trigger: TriggerInfo     # cron / api / replay,含触发人、时间
    biz_events: pl.DataFrame
    fin_entries: pl.DataFrame
    biz_groups: pl.DataFrame # 按 biz_key 聚合
    fin_groups: pl.DataFrame
    matches: list[Match]
    unmatched_biz: pl.DataFrame
    unmatched_fin: pl.DataFrame
    classified: list[ClassifiedDiff]
    error: ErrorInfo | None
```

### 2.3 节点契约

| 节点 | 输入 | 输出 | 失败处理 |
|---|---|---|---|
| `load` | `trigger.csv_path` | `biz_events`/`fin_entries` 两个 DataFrame | schema 不匹配 → fail，记 audit，不入下游 |
| `aggregate` | 两个原始 DF | 两个按 `biz_key` 聚合的 DF（金额/税额求和、最早/最晚事件时间） | 空数据 → 标记 `batch_empty` 但不报错 |
| `match` | 两个聚合 DF | `matches: list[Match]` + `unmatched_*` | 单条匹配异常不阻断；记录到 `error_records` 后继续 |
| `classify` | **不完美匹配**（有金额/时点差异的 `matches`）+ `unmatched_*` | `classified: list[ClassifiedDiff]` | LLM 调用失败 → 降级为"未归因 + 人工复核"标记 |
| `persist` | `classified` + `matches` | DB 写入 + 返回 batch summary | DB 写失败 → 重试 3 次（指数退避 1s/4s/16s），最终失败告警 |

### 2.4 匹配节点（F3）算法要点

```python
def match(state: ReconState) -> ReconState:
    # 1. 按 biz_key 做 outer join
    joined = state.biz_groups.join(
        state.fin_groups, on="biz_key", how="outer", suffix="_fin"
    )

    # 2. 一对一容差匹配 (F3.3)
    TOLERANCE = Decimal("0.02")
    matched_one_to_one = joined.filter(
        pl.col("biz_amount").is_not_null()
        & pl.col("fin_amount").is_not_null()
        & ((pl.col("biz_amount") - pl.col("fin_amount")).abs() <= TOLERANCE)
    )

    # 3. 一对多 / 多对多 (F3.2):按合同号二次聚合后再容差比对

    # 4. 时点差异预判 (F3.4)
    matched_with_timing = matched_one_to_one.with_columns(
        timing_diff_days=(pl.col("fin_post_date") - pl.col("biz_event_time")).dt.days()
    )

    # 5. 每条 match 携带 match_path JSON:
    #    {"rule": "amount_equal", "tolerance": 0.02,
    #     "biz_keys": [...], "entry_ids": [...]}

    return state.replace(matches=..., unmatched_biz=..., unmatched_fin=...)
```

工程要点：

- Polars lazy frame + `collect(streaming=True)`；100 万级用按 `biz_key` hash 分 8 片并行
- 容差常量必须用 `Decimal`，禁止 float
- `match_path` JSON **每条规则命中都要落**，是 PRD F4.1 审计追溯的载体

### 2.5 归因节点（F4）— LLM 边界使用

六类归因强制分类，**前 5 类用规则，第 6 类才用 LLM**：

```python
def classify_one(diff: Diff) -> ClassifiedDiff:
    # 1. 时点差异:金额一致 + 时点 ≤ T+3
    if diff.amount_equal and diff.timing_diff_days <= 3:
        return ClassifiedDiff(type="TIMING", confidence=1.0, source="rule")

    # 2. 口径差异:含税 vs 不含税推算
    if abs(diff.biz_amount - diff.fin_amount * (1 + TAX_RATE)) < TOLERANCE:
        return ClassifiedDiff(type="CALIBER", confidence=0.95, source="rule")

    # 3. 粒度差异:1:N 累加检查
    if diff.fin_count > 1 and abs(diff.biz_amount - diff.fin_sum) < TOLERANCE:
        return ClassifiedDiff(type="GRANULARITY", confidence=0.95, source="rule")

    # 4. 科目差异:映射表外
    if diff.subject_code not in MAP_RULES.keys():
        return ClassifiedDiff(type="SUBJECT", confidence=1.0, source="rule")

    # 5. 缺失差异:一方为空
    if diff.fin_amount is None or diff.biz_amount is None:
        return ClassifiedDiff(type="MISSING", confidence=1.0, source="rule")

    # 6. 兜底金额差异:此处调 LLM 生成自然语言解释,归因类型已定
    explanation = llm_explain(
        diff,
        cited_fields=["biz_amount", "fin_amount",
                      "biz_event_time", "fin_post_date"],
        prompt_template=AMOUNT_DIFF_PROMPT,
    )
    return ClassifiedDiff(
        type="AMOUNT",
        confidence=explanation.confidence,
        source="llm",
        llm_citation=explanation.cited_values,
    )
```

LLM 调用纪律（PRD F4.3 落地）：

- Prompt 硬编码"必须引用 `cited_fields` 中的具体值，不得编造字段"
- LLM 输出走 pydantic JSON schema 强约束，校验失败 retry 1 次后降级为 `confidence=0.0, need_review=True`
- 调用频率：只对前 5 类规则都不命中的 diff 调用，预期占比 < 10%

### 2.6 性能与可观测

| 指标 | 目标 | 实现 |
|---|---|---|
| 100 万条 ≤ 30 分钟 | PRD 非功能 | Polars + 分片并行；LLM 调用 < 1 万次 × 200ms ≤ 4 分钟 |
| 失败自动重试 3 次 | PRD 非功能 | LangGraph checkpoint + 节点级 retry decorator |
| trace_id 全链可达 | PRD F4.1 | `batch_id` → `match_id` → `audit_log.trace_id` 三层串联 |

---

## 3. 对话层（agent_service）

### 3.1 Query Loop 主结构（移植自 CC `query.ts`）

```python
async def query_loop(
    user_msg: str,
    session: SessionState,
    tools: list[Tool],
    perm_engine: PermissionEngine,
) -> AsyncIterator[StreamEvent]:
    messages = session.history + [UserMessage(user_msg)]
    while True:
        # 1. 调 Claude API streaming
        async for event in claude_stream(
            messages, tools, system=build_system(session)
        ):
            yield event  # 经 WebSocket 推到前端

        assistant_msg = collect_assistant(events)
        messages.append(assistant_msg)

        # 2. 没有 tool_use → 终止
        tool_uses = extract_tool_uses(assistant_msg)
        if not tool_uses:
            session.history = messages
            return

        # 3. 逐个执行 tool_use
        tool_results = []
        for tu in tool_uses:
            perm = perm_engine.check(tu.name, tu.input, session.user)
            if perm.is_ask:
                approved = await ask_user(tu, perm.reason)
                if not approved:
                    tool_results.append(
                        ToolResult(tu.id, error="user_denied")
                    )
                    continue
            elif perm.is_deny:
                tool_results.append(ToolResult(tu.id, error=perm.reason))
                continue

            audit.log(
                trace_id=session.trace_id, tool=tu.name,
                input=tu.input, user=session.user,
            )
            try:
                result = await find_tool(tools, tu.name).call(tu.input, session)
                tool_results.append(ToolResult(tu.id, content=result))
            except Exception as e:
                tool_results.append(ToolResult(tu.id, error=str(e)))

        messages.append(UserMessage(tool_results=tool_results))
        # 4. 回到 while 顶部,让 LLM 看到 tool_result 继续
```

与 CC 的差异：去掉 chain tracking、自动压缩、子 agent fork、SDK status；保留 streaming、tool_use/tool_result 闭环、权限 hook。

### 3.2 工具清单（MVP 9 个）

| 工具名 | 用途 | 输入关键字段 | 权限级别 | 对应 PRD |
|---|---|---|---|---|
| `query_recon_summary` | 查批次匹配率、各类差异分布、Top N | `batch_id`（可选，缺省取最近一次 `success` 批次） | L0 只读 | F6.1 |
| `query_diff_detail` | 查单条差异详情（原始字段 + 匹配路径） | `recon_id` 或 `biz_key` | L0 只读 | F4.1 |
| `replay_match_path` | 回放某 recon 的规则命中链 | `recon_id` | L0 只读 | F4.1 |
| `explain_diff` | LLM 解释差异（必引用原始字段） | `recon_id` | L0 只读 | F4.3 |
| `query_history` | 检索相似历史差异（pgvector） | `recon_id` | L0 只读 | PRD 8 |
| `confirm_diff` | 单条复核通过 | `recon_id`, `note` | **L1**（< 1 万自动；≥ 1 万 ask 主管） | F5.1 / F5.2 |
| `reject_classification` | 驳回 LLM 归因，回退到待人工 | `recon_id`, `reason` | L1 | F5.1 |
| `batch_confirm` | 批量确认一批 recon（按 filter） | `filter` JSON, `max_count` | **L2**（强制 ask） | F5.1 |
| `trigger_rerun` | 触发整个批次重跑 | `batch_id`, `reason` | **L2**（强制 ask） | 隐含 F1.3 |

`export_report`（F6.3 PDF/Excel）留到后续阶段，MVP 不做。

### 3.3 权限引擎（移植自 CC `permissions.ts`）

```python
@dataclass(frozen=True)
class PermissionRule:
    tool_name: str
    matcher: Callable[[dict], bool]
    decision: Literal["allow", "deny", "ask"]
    reason: str

DEFAULT_RULES = [
    PermissionRule(
        "confirm_diff",
        lambda inp: get_diff_amount(inp["recon_id"]) >= Decimal("10000"),
        "ask",
        "单笔金额 ≥ 1 万元需主管二级审批 (PRD F5.2)",
    ),
    PermissionRule("batch_confirm", lambda _: True, "ask", "批量操作强制确认"),
    PermissionRule("trigger_rerun", lambda _: True, "ask", "重跑会覆盖现有结果"),
]
```

`ask` 决策走 WebSocket 推 `permission_request`，前端弹审批框，主管点同意才回写 `permission_response`。**审批人身份用独立会话 token 校验**，不能让操作人自己批自己。

### 3.4 上下文构造（移植自 CC `context.ts`）

每个 turn 注入的 System Prompt：

```text
你是内部对账 Agent。当前会话上下文:
- 用户: {user.name} ({user.role})  # 会计 / 主管 / 审计
- 当前批次: batch_id=2026-05-14-001, 状态=已完成归因
- 摘要: 匹配 95.3% (47650/50000), 待复核 2350 条
- 差异分布: TIMING=1820, CALIBER=410, GRANULARITY=85, MISSING=22, AMOUNT=13
- 最近 5 条复核操作: ...

规则:
1. 你只能通过工具操作数据,不得编造字段值
2. 引用差异时必须给出 recon_id
3. 不要主动写库,所有写操作都通过工具
4. 涉及金额时使用 Decimal,不要做浮点运算
```

每次 turn 都重新拼装，保证状态最新。

### 3.5 WebSocket 协议

| 方向 | 事件 | 用途 |
|---|---|---|
| C→S | `user_message` | 用户输入 |
| C→S | `permission_response` | 审批结果 |
| S→C | `assistant_chunk` | LLM 流式 token |
| S→C | `tool_call` | 工具开始执行（含 input） |
| S→C | `tool_result` | 工具结果 |
| S→C | `permission_request` | 需要审批 |

---

## 4. 数据层与审计追溯

### 4.1 表结构（在 PRD 基础上补全）

PRD 已定义 `biz_event` / `fin_entry` / `recon_result`，工程补 4 张：

```sql
-- 补充表 1:批次(每次跑批一行,作为 trace 根)
recon_batch(
  batch_id       text pk,
  trigger_type   text,   -- 'cron' | 'api' | 'replay' | 'agent_rerun'
  trigger_user   text,
  trigger_reason text,
  started_at     timestamptz,
  finished_at    timestamptz,
  status         text,   -- 'running' | 'success' | 'failed' | 'partial'
  summary        jsonb,
  error          jsonb
)

-- 补充表 2:审计日志(所有写操作 + LLM 调用)
audit_log(
  audit_id   bigserial pk,
  trace_id   text not null,   -- = batch_id 或 session 关联 trace
  ts         timestamptz default now(),
  actor      text not null,   -- user_id / 'system' / 'llm'
  action     text not null,   -- 'tool_call' | 'llm_call' |
                              -- 'permission_grant' | 'db_write'
  target     text,            -- recon_id / batch_id / ...
  payload    jsonb,           -- 工具 input、LLM prompt/response、字段前后值
  ip_addr    inet
)
CREATE INDEX idx_audit_trace_ts ON audit_log(trace_id, ts);

-- 补充表 3:科目映射规则(PRD F2,MVP 用静态种子)
map_rules(
  rule_id      bigserial pk,
  conditions   jsonb,        -- {biz_line, category, payment_method}
  subject_code text,
  version      int,
  approved_by  text,
  approved_at  timestamptz,
  active       bool
)
CREATE INDEX idx_map_active ON map_rules(active) WHERE active = true;

-- 补充表 4:历史差异向量索引(PRD 8 pgvector)
diff_history(
  recon_id    text pk,
  embedding   vector(1024),    -- bge-m3 1024 维
  diff_type   text,
  resolution  text,
  resolved_at timestamptz
)
```

### 4.2 trace_id 串联

```
recon_batch(batch_id="2026-05-14-001")  ← trace_id 根
  ├─ recon_result(recon_id="r-2026-05-14-001-00042",
  │              trace_id="2026-05-14-001")
  │    ├─ audit_log(action="llm_call",
  │    │           payload={prompt, response, cited_fields})
  │    └─ audit_log(action="rule_hit",
  │                payload={rule_id, matched_fields})
  ├─ audit_log(action="tool_call", actor="user:lily",
  │            tool="confirm_diff", target="r-...-00042")
  └─ audit_log(action="permission_grant",
               actor="user:zhang_manager")
```

任意一条 `recon_result` 都能反查整条链 — 落地 PRD 9「审计可从任一对账结果反查到原始业务事件和匹配规则」。

### 4.3 数据库角色（强制隔离）

```sql
-- pipeline_role:跑批用,可写原始表 + recon_result
GRANT INSERT, UPDATE
  ON biz_event, fin_entry, recon_result, recon_batch
  TO pipeline_role;

-- agent_role:对话层用,原始表只读、recon_result 可改 status
GRANT SELECT ON biz_event, fin_entry TO agent_role;
GRANT SELECT, UPDATE(status, reviewed_by, reviewed_at)
  ON recon_result TO agent_role;
GRANT INSERT ON audit_log TO agent_role;

-- 审计角色:全只读 + audit_log 不可删
GRANT SELECT ON ALL TABLES IN SCHEMA recon TO auditor_role;
REVOKE DELETE ON audit_log FROM PUBLIC;
```

兜底：即使 LLM 越权请求"删掉某条 recon_result"，DB 直接 reject。

### 4.4 数据保留

| 表 | 保留期 | 说明 |
|---|---|---|
| `biz_event` / `fin_entry` | 5 年 | 按月分区，老分区转冷存 |
| `recon_result` | 5 年 | 同上 |
| `audit_log` | ≥ 5 年 | **不可删**，REVOKE DELETE |
| `recon_batch` | 5 年 | 摘要级，体量小 |
| `diff_history` | 2 年 | pgvector 索引大，老数据归档 |

### 4.5 pgvector 用法

只在 `explain_diff` / `query_history` 工具里用：

```python
async def query_similar_diffs(recon_id: str, top_k: int = 5) -> list[dict]:
    target = await db.fetch_one(
        "SELECT embedding FROM diff_history WHERE recon_id = $1",
        recon_id,
    )
    if not target:
        diff = await db.fetch_recon(recon_id)
        text = f"{diff.diff_type} {diff.diff_amount} {diff.match_path['rule']}"
        emb = await embedding_client.embed(text)
    else:
        emb = target.embedding
    return await db.fetch_all(
        """SELECT recon_id, diff_type, resolution,
                  embedding <=> $1 AS distance
           FROM diff_history
           ORDER BY embedding <=> $1
           LIMIT $2""",
        emb, top_k,
    )
```

检索结果只作为 LLM 解释的参考素材，**不能用来自动归因**。这条要写进 prompt：「以下相似案例仅供参考，归因决策必须基于当前数据」。

---

## 5. 错误处理与可观测

### 5.1 失败模式矩阵

| 失败点 | 触发原因 | 响应策略 | PRD 对应 |
|---|---|---|---|
| **load 节点** schema 不匹配 | CSV 字段变更 | 整批 fail；audit 记录；通知运维 | F1.3 不得静默丢数 |
| **match 节点** 单条异常 | 脏数据 / decimal 溢出 | 跳过该条 → `unmatched` 表 → 标记 `error_record` 继续 | F1.3（部分降级） |
| **classify 节点** LLM 失败 | 网络 / 限流 / JSON 校验 | 重试 1 次 → 降级 `confidence=0.0, need_review=True` | F4.3 不得幻觉 |
| **persist 节点** DB 写失败 | 锁 / 磁盘 | 指数退避重试 3 次（1s/4s/16s）→ 最终失败告警 + checkpoint 留状态 | 非功能 6.2 |
| **WebSocket 断连** | 网络 / 浏览器关 | 自动重连；session.history 服务端保留 30 分钟 | — |
| **工具执行异常** | DB 锁 / 参数非法 | tool_result 返回 error 给 LLM 决定下一步 | — |
| **权限审批超时** | 主管未响应 | 5 分钟 timeout → 工具返回 `pending`；用户可重发 | F5.2 |

### 5.2 监控指标（最小集）

```
recon_pipeline_duration_seconds{node, batch_id, status}    # 直方图
recon_match_rate{batch_id}                                 # gauge
recon_diff_count{batch_id, diff_type}                      # 6 类各一
recon_llm_call_total{purpose, status}
recon_llm_call_duration_seconds{purpose}                   # 直方图
recon_audit_log_writes_total                               # 永远增长
agent_tool_calls_total{tool_name, decision}                # decision=allow/deny/ask
agent_permission_denied_total{tool_name, reason}           # 安全信号
```

### 5.3 告警规则

| 告警 | 阈值 | 动作 |
|---|---|---|
| 匹配率 < 95% | PRD 验收红线 | 企微 + 邮件，财务主管 |
| 跑批最终失败 | retry 3 次后 | 同上 |
| `permission_denied` 异常突增 | 5 分钟 > 10 次 | 安全运营群 |
| `audit_log` 写入卡住 | 跑批进行中 10s 无新增 | 立即 oncall |
| 单批 LLM 费用 > 100 元 | 成本失控 | 自动暂停 LLM + 通知 |

### 5.4 工程要点

- 所有日志携带 `trace_id`（= batch_id 或 session_id），JSON 格式
- LLM 每次调用单独入 `audit_log`，**payload 保留完整 prompt + response**
- pipeline 跑完，summary 写一次到 `recon_batch.summary` JSON，作为人类可读快照
- `/admin/replay/{batch_id}` 接口，用历史输入重跑做回归

---

## 6. 测试策略

### 6.1 三层金字塔

```
       ┌─────────────────────────────┐
       │  E2E 回放验证(数月历史)     │  PRD 9 验收
       └─────────────────────────────┘
     ┌─────────────────────────────────┐
     │  集成测试(pipeline + agent)     │  跑通骨+皮全链
     └─────────────────────────────────┘
   ┌─────────────────────────────────────┐
   │  单元测试(规则/工具/权限/归因)      │  PR 必跑
   └─────────────────────────────────────┘
```

### 6.2 单元测试关键集

| 模块 | 重点 case | 数量预估 |
|---|---|---|
| Polars 匹配引擎 | 一对一精确、一对一容差、一对多分摊、多对多、空表、Decimal 边界 | ~20 |
| 归因规则 | 6 类各 3+ 个、置信度边界、规则不命中 → LLM 兜底 | ~25 |
| 权限引擎 | confirm < 1w 自动通过、≥ 1w ask、batch 强制 ask、rerun 强制 ask | ~10 |
| 工具执行 | 9 个工具各 happy path + 1 错误 path | ~18 |
| trace 串联 | 给定 recon_id 反查完整链 | ~5 |

LLM 调用在单元测试中 stub 掉，用 `fake_llm_client` 返回固定 JSON。

### 6.3 集成测试 Fixture（5 组）

| Fixture | 设计意图 |
|---|---|
| `clean_100pct_match` | 全匹配，验证 happy path |
| `mixed_six_diff_types` | 6 类归因每类至少 5 条，验证规则覆盖 |
| `large_amount_review` | 含 3 条 ≥ 1 万元差异，验证主管审批流 |
| `llm_only_fallback` | 构造前 5 类不命中边界，验证 LLM 兜底 + 引用 |
| `partial_failure` | 故意污染 5 条数据，验证降级不阻断 |

每组都跑：`load → ... → persist → 对话查询 → 审批 → 重新查询`，断言最终 audit_log 链完整。

### 6.4 PRD 9 验收对齐

| PRD 验收项 | 实现方式 |
|---|---|
| 3 个月历史回放，匹配率 ≥ 95% | `/admin/replay` 接口跑历史 CSV，断言阈值 |
| 500 条差异归因抽样准确率 ≥ 90% | 财务人工标注 500 条 → 跑 classify → 对比 |
| 100 万数据 ≤ 30 分钟 | 合成数据 + Locust 压测；不达标按 §2.6 分片调参 |
| 审计反查完整 | 随机抽 100 条 recon_id，递归 trace 检查每环节 audit_log |

### 6.5 不做的事

- 不写 LLM 真实调用的回归测试（不稳定且贵）
- 不测 UI（MVP 没有自己的前端）
- 不做混沌工程（MVP 太早）

---

## 7. MVP 完成定义

MVP 视为完成，当：

1. 5 个 LangGraph 节点全部实现并通过单元测试
2. 9 个对话层工具全部实现并通过单元测试
3. 5 组集成 Fixture 全部通过端到端
4. 权限审批闭环可演示（含 ≥ 1 万元单笔的主管审批）
5. 任一 `recon_id` 都能从对话层查到完整 trace 链
6. README 写清楚怎么用 CSV 跑一遍 + 怎么连对话层会话

明确不在 MVP 完成定义内：性能压测达标、真实数据源接入、UI、PRD 2 发票场景。

---

## 8. 未来演进

按优先级：

1. **真实数据源接入**：F1.1 Kafka + F1.2 ERP，替换 CSV loader
2. **F2 映射表 UI**：管理界面 + 版本审批流
3. **F6 报告**：PDF/Excel 导出（J6.3）
4. **前端**：复核台 Web UI
5. **PRD 2 发票**：复用本架构的对话层 + 权限 + 审计，新增一条 invoice_pipeline
6. **多租户**：按 tenant_id 隔离

---

## 9. 风险登记（与 PRD 10 对齐 + 工程风险）

| 风险 | 应对 |
|---|---|
| 科目映射表初期不全（PRD 10） | MVP 提供 `map_rules` 表 + 种子数据；映射缺失 → `SUBJECT` 归因转人工 |
| LLM 归因幻觉（PRD 10） | §2.5 prompt 强制引用 + pydantic 校验 + 降级机制 |
| Polars 100 万性能未达 | §2.6 分片并行；预留 ClickHouse 兜底 |
| 权限被绕过 | §4.3 DB role 双层兜底；不靠 LLM 自律 |
| LLM API 抖动 | 重试 1 次 + 降级，不阻断主流程 |
| `audit_log` 写入阻塞主流程 | 同步写主操作，异步 flush 非关键字段 |
