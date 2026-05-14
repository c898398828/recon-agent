# Recon Agent — 内部对账 Agent (MVP)

混合架构: **流程为骨** (LangGraph 5 节点) + **对话为皮** (Claude Code 风格 query loop + 9 工具)。

## 架构概览

- **`recon_pipeline`**: 跑批流程层 (LangGraph) — load → aggregate → match → classify → persist
- **`agent_service`**: 对话层 (FastAPI + WebSocket) — Tool 注册表 + 权限引擎 + query loop
- **`shared`**: 通用 (DB ORM、LLM 客户端、审计 logger、配置)
- **PostgreSQL + pgvector** 共享存储 (7 张业务表 + alembic_version)

详细设计参见 `docs/superpowers/specs/2026-05-14-financial-recon-agent-design.md`。

## 快速开始

### 1. 准备环境

需要:
- Python 3.10+ (项目实测在 3.14.4 运行)
- Docker Desktop
- Git

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
docker compose up -d
```

### 2. 初始化 DB

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
```

如果是全新数据库, 创建 3 个角色:
```powershell
docker compose exec -T postgres psql -U recon -d recon -c "
CREATE ROLE pipeline_role;
CREATE ROLE agent_role;
CREATE ROLE auditor_role;
GRANT INSERT, UPDATE ON biz_event, fin_entry, recon_result, recon_batch, audit_log TO pipeline_role;
GRANT SELECT ON biz_event, fin_entry TO agent_role;
GRANT SELECT ON recon_result TO agent_role;
GRANT UPDATE(status, reviewed_by, reviewed_at) ON recon_result TO agent_role;
GRANT INSERT ON audit_log TO agent_role;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO auditor_role;
"
```

并 seed 一条 6001 科目映射:
```powershell
docker compose exec -T postgres psql -U recon -d recon -c "
INSERT INTO map_rules (conditions, subject_code, active, approved_by) VALUES ('{}', '6001', true, 'seed');
"
```

### 3. 跑一次对账 (CSV 模式)

```powershell
.venv\Scripts\python.exe scripts\run_recon.py
```

或指定自定义 CSV:
```powershell
.venv\Scripts\python.exe scripts\run_recon.py path\to\biz.csv path\to\fin.csv
```

### 4. 启动对话服务

```powershell
.venv\Scripts\uvicorn.exe recon_agent.agent.app:app --port 8000
```

WebSocket 入口: `ws://localhost:8000/ws`

健康检查: `curl http://localhost:8000/health`

### 5. 测试对话 (用 wscat 或 websocat)

```powershell
# 装 wscat
npm i -g wscat
wscat -c ws://localhost:8000/ws
> {"type": "user_message", "content": "最近一次对账批次什么情况?"}
```

## 测试

```powershell
.venv\Scripts\python.exe -m pytest -v              # 全量
.venv\Scripts\python.exe -m pytest tests\pipeline  # 流程层
.venv\Scripts\python.exe -m pytest tests\agent     # 对话层
.venv\Scripts\python.exe -m pytest tests\integration  # 端到端
```

当前测试用例: 51 个全部通过。

## 项目结构

```
recon_agent/
├── shared/          # config, db, orm, models, audit, llm
├── pipeline/        # LangGraph 流程层
│   ├── state.py
│   ├── retry.py
│   ├── graph.py
│   └── nodes/       # load, aggregate, match, classify, persist
└── agent/           # 对话层
    ├── tool.py
    ├── permissions.py
    ├── session.py
    ├── context.py
    ├── query_loop.py
    ├── ws_protocol.py
    ├── app.py
    └── tools/       # 9 个工具
migrations/          # alembic 7 表 schema
tests/               # shared + pipeline + agent + integration
docs/superpowers/    # 设计文档与实施计划
data/samples/        # 样例 CSV
scripts/             # 命令行入口
```

## 已知限制 (MVP)

- F1 数据接入仅支持 CSV (Kafka / ERP 真实接入在路线图上)
- F2 映射表管理: 仅 DB 直写, 无 UI
- F6 报告: 仅 console 输出, 无 PDF/Excel 渲染
- LLM stub: 默认 `LLM_STUB=true`, 走 FakeLLMClient; 设为 `false` 才调真 Anthropic API
- `query_history` 的 embedding 计算是占位 (零向量), 真实 bge-m3 接入在路线图上
- 不含 PRD 2 发票场景

## 未来路线

按优先级:
1. 真实数据源 (Kafka / ERP)
2. F2 映射表 UI + 版本审批
3. F6 报告导出 (PDF/Excel)
4. 复核台 Web UI
5. PRD 2 发票三单匹配
6. 多租户
