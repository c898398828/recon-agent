# UI + 真 LLM 端到端 smoke 步骤

## 前置
- `.env`: LLM_STUB=false, LLM_PROTOCOL=anthropic, SECRET_KEY=<your_key>, BASE_URL=<proxy_or_blank>
- `docker compose up -d` + `alembic upgrade head`
- `py scripts/seed_users.py`
- `py scripts/run_recon.py` (生成 demo batch,含金额差异)
- `cd frontend && npm run build`
- `.venv\Scripts\uvicorn.exe recon_agent.agent.app:app --port 8000`

## 场景 1:会计纯按钮闭环
1. http://localhost:8000 → 跳 /login
2. alice / alice123
3. /dashboard 看到批次摘要 + 待复核列表
4. /batches → 点最新 batch → /batches/{id}
5. 点一条 status=diff 的 row → DiffDetailDrawer 弹出
6. 看到差异详情 + ReconActions
7. 小额差异:点"确认" → toast"已确认" → drawer 关 → 表格刷新
8. 大额差异(amount >= 10000):点"确认" → toast"已提交主管审批"

## 场景 2:主管异步审批
1. 右上角 logout
2. bob / bob123
3. 自动看到 /dashboard 主管视图
4. /approvals → 看到上一步留下的 pending
5. 点 row → ApprovalDecisionDialog
6. 看 tool_input,填备注,点"批准"
7. toast"已批准"

## 场景 3:AI 对话 + LLM 触发大额
1. 重登 alice
2. 点右下角浮动按钮 → ChatDrawer
3. 输入:"批量确认 batch_id=<刚跑的 batch> 下所有差异,最多 10 条,调用 batch_confirm 工具"
4. drawer 内应看到:
   - 流式 markdown 输出(LLM 提示规则)
   - tool_call 卡片 batch_confirm({...})
   - 黄底"已加入审批队列"卡片
   - turn_end
5. logout → bob → /approvals → 看到这条 pending → approve
6. logout → alice → /batches/{id} → 验证刚才那批 status 变 confirmed
