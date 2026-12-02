# frontend

智能运维助手前端（Vue 3 + Pinia + vue-router，无新 UI 框架）。

## 开发 / 构建

```bash
pnpm dev        # 本地开发（/api 代理到 127.0.0.1:8000）
pnpm build      # vue-tsc --noEmit && vite build
```

纯前端演示：默认 `VITE_USE_MOCK=true`（缺省即视为 true），登录与 SSE 均走 mock。

真实对话配置 `VITE_USE_MOCK=false`。界面向 `POST /api/v1/assistants/default/messages` 提交消息，随后订阅 `GET /api/v1/runs/{run_id}/events`。首次提交分配会话，追问沿用响应中的 `conversation_id`。真实请求和 SSE 订阅都携带当前登录令牌。

## SSE 断线续传验证说明（useSse.ts）

协议依据 `开发文档/07-接口契约.md` §4：`id` 行即 sequence；客户端携带
`Last-Event-ID: N` 重连时服务端从 N+1 补发（Redis Stream `0-{seq}`，独占下界）。
本实现（src/composables/useSse.ts）保证：

1. **Last-Event-ID 断线续传**：重连自动携带 `Last-Event-ID = 已收到的最大 sequence`。
2. **sequence 单调去重**：同一 run_id 内 `id <= 上次` 的事件（重复/乱序）直接丢弃。
3. **指数退避重连**：1s→2s→4s→8s 封顶 + ±20% 抖动；默认最多 3 次（`maxRetries`）。
4. **终态即停**：收到 `run.completed / run.failed / run.canceled` 不再重连；
   `run.failed(code=CONV-1022)` 视为缓冲过期（BUFFER_EXPIRED），UI 应提示中断。

### 手动验证（mock 模拟断线）

无测试框架，采用 mock 注入 + 手动验证路径：

1. 在 `frontend/.env.local` 写入：
   ```
   VITE_USE_MOCK=true
   VITE_SSE_MOCK_DROP=3
   ```
2. `pnpm dev` 打开对话页发起分析。预期：事件 1–3 正常出现，随后流"断开"；
   约 1s 后自动重连，事件从 4（= Last-Event-ID 3 之后）继续补发，
   无重复、无跳序，直至 `run.completed`。
3. 在真实模式的 DevTools Network 中验证，重新订阅的 GET 请求携带上次接收的 `Last-Event-ID`。
4. 将 `VITE_SSE_MOCK_DROP` 调大到事件总数以上 → 一次播完，行为与原 mock 一致。
5. 回归去重：把断点设在 `text.delta` 分片中间（如 DROP=8），确认正文无缝拼接、
   citations/candidates 仍各出现一次。

真实模式（`VITE_USE_MOCK=false`）下，用 DevTools 的 Network offline 切换或
重启后端模拟断流，验证逻辑与上述一致（重连带 Last-Event-ID，退避间隔递增）。
