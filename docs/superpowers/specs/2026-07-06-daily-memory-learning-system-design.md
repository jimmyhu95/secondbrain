# Daily Memory Learning System Design

日期：2026-07-06

## 背景

当前私有 SecondBrain 已部署在云服务器上，并通过公开 MCP 地址供本机和其他终端 agent 使用。现有能力包括：

- SecondBrain API：存储、检索、embedding、文档处理。
- SecondBrain MCP wrapper：提供 `save`、`recall`、`forget`、`document_*` 等工具。
- 软 `scope` 分类：`save(content, scope)` 将记忆保存到默认索引并附加内部 scope marker；`recall(query, scope)` 检索后过滤同 scope 结果。
- 跨端入口：不同 agent 通过同一个 MCP 地址读写同一套私有记忆库。

现有系统不会自动学习用户。它只在 agent 主动调用 `save` 时保存记忆，在 agent 主动调用 `recall` 时检索记忆。本设计新增一个每日后台学习层，使系统在用户授权的会话结束摘要基础上，逐步维护用户画像、协作规则、项目画像和偏好时间线。

## 目标

1. 每次会话结束后，由用户自行判断是否需要沉淀长期记忆；只有在用户明确要求时，agent 才精炼会话摘要并上传到 SecondBrain，而不是上传完整对话。
2. 每日后台 learner 异步读取上一日摘要，进行反思、提炼、去重、脱敏、分类和冲突检测。
3. 使用 LangMem 的后台学习思想：把记忆形成放到会话外异步执行。
4. 使用 Letta 的 memory blocks 思想：维护稳定的用户画像、用户偏好和 agent 协作规则。
5. 使用 Graphiti/Zep 的时间思想：对偏好、配置、决策变化保留来源、时间和 superseded 关系。
6. 使用 Cognee 的 memify 思想：每日不仅新增记忆，还要合并、强化、剪枝和降权。
7. 使用 OpenMemory MCP 的跨端理念：所有本机和其他终端 agent 仍通过 MCP 读写同一套记忆库。

## 非目标

- 不训练或微调大模型权重。
- 不自动抓取完整聊天记录。
- 不把 token、password、cookie、私钥等敏感凭据写入记忆库。
- 不在当前服务器上引入 Neo4j、Zep Server 或完整 Graphiti 生产栈。
- 不修改 SecondBrain 核心存储和 embedding 逻辑。
- 不把每日 learner 放在请求热路径中影响 agent 实时响应。

## 总体架构

```text
本机/其他终端 Agent
  |
  | 用户明确要求后：生成结构化 session summary
  v
secondbrain MCP
  |
  | save(scope=session:<id> / project:<name>)
  v
SecondBrain 默认索引
  |
  | 每日 03:30 secondbrain-learner 异步读取上一日摘要
  v
secondbrain-learner 容器
  |
  | 提炼、去重、脱敏、分类、冲突检测、memify
  v
长期 memory blocks + project memories + timeline memories
  |
  | save(scope=global:* / project:* / topic:* / client:*)
  v
SecondBrain 私有记忆库
  |
  | 新会话开始：agent recall 相关 scope
  v
前端 agent 上下文增强
```

## 组件

### 1. Session Summary Contract

会话结束时是否生成摘要和上传，由用户自行判断。只有在用户明确要求“总结并保存到记忆库”时，agent 才生成结构化摘要并通过 MCP `save` 上传。摘要是 learner 的主要输入。

推荐 scope：

```text
session:<YYYY-MM-DD>-<agent>-<short-id>
project:<项目名>
```

推荐内容格式：

```json
{
  "schema": "session_summary.v1",
  "session_id": "2026-07-06-codex-001",
  "agent": "codex",
  "started_at": "2026-07-06T14:00:00+08:00",
  "ended_at": "2026-07-06T15:20:00+08:00",
  "scopes": ["project:secondbrain", "global:user-preferences"],
  "user_goal": "升级私有 SecondBrain，使其能每日后台学习并越来越懂用户。",
  "decisions": [
    {
      "decision": "采用每日后台学习系统，而不是完整图谱生产栈。",
      "reason": "当前服务器内存约 3.6GiB，不适合同时运行 SecondBrain 和重型图数据库。"
    }
  ],
  "facts": [
    "私有 MCP 地址为 https://your-secondbrain-mcp.example/。",
    "当前 scope 分类采用 MCP wrapper 软 marker。"
  ],
  "preference_signals": [
    "用户偏好容器化部署，方便迁移和回滚。",
    "用户希望 agent 先验证线上状态，再下结论。"
  ],
  "agent_corrections": [
    "不要默认认为 SecondBrain 会每天自动学习。"
  ],
  "sensitive_exclusions": [
    "不要保存 token、password、cookie、私钥或完整日志。"
  ],
  "candidate_memories": [
    {
      "type": "preference",
      "scope": "global:user-preferences",
      "content": "用户偏好服务容器化部署，重视迁移便利性。"
    }
  ]
}
```

### 2. SecondBrain Learner

新增 `secondbrain-learner` 容器，默认每天 03:30 运行一次。它可以由 systemd timer、cron 或 Docker one-shot job 触发。第一阶段使用定时 one-shot，避免长期占用内存。

职责：

- 检索上一日 `session:*`、`project:*` 和手动保存的候选摘要。
- 调用 LLM 对摘要进行反思和提炼。
- 过滤敏感内容。
- 生成长期记忆候选。
- 对候选做去重、冲突检测和分类。
- 更新 memory blocks。
- 生成 daily-learning-report。
- 将高置信、低敏感的结果保存回 SecondBrain。
- 将敏感、冲突、低置信内容写入 review 队列，不自动保存。

资源约束：

- 每日低峰运行。
- 并发为 1。
- 每次处理窗口默认为过去 24 小时。
- 每次最多处理固定数量摘要，避免挤占 SecondBrain API。
- 所有 LLM 调用超时、重试和限额都要可配置。

### 3. Memory Blocks

使用 Letta 式 memory blocks 表达稳定画像。每个 block 既保存到 SecondBrain，也在 learner 的本地状态中保留版本和来源。

推荐 blocks：

```text
global:user-profile
global:user-preferences
global:agent-rules
global:learning-digest
project:<项目名>
topic:<主题名>
client:<客户名>
```

`global:user-profile`：

- 用户长期背景、工作领域、重要项目类型。
- 不保存敏感身份凭据。

`global:user-preferences`：

- 工作方式偏好。
- 部署偏好。
- 文档和验证偏好。
- 隐私和安全偏好。

`global:agent-rules`：

- agent 与用户协作时应遵守的长期规则。
- 例如：涉及服务器状态必须验证；不要在聊天中输出 token；结束会话时提炼可复用记忆。

`global:learning-digest`：

- 最近 7 到 30 天的高层学习摘要。
- 供前端 agent 启动时快速 recall。

`project:<项目名>`：

- 项目事实、架构、部署、决策、约束和未完成事项。

### 4. Temporal Memory

使用轻量时间线，而不是完整图数据库。

每条长期记忆应包含：

```json
{
  "memory_id": "mem_...",
  "type": "preference|fact|decision|rule|project_state",
  "scope": "global:user-preferences",
  "content": "用户偏好容器化部署。",
  "source_session": "2026-07-06-codex-001",
  "source_summary_id": "doc_...",
  "observed_at": "2026-07-06T15:20:00+08:00",
  "valid_from": "2026-07-06T15:20:00+08:00",
  "valid_to": null,
  "status": "active",
  "confidence": 0.93,
  "supersedes": [],
  "superseded_by": null
}
```

当新记忆与旧记忆冲突：

- 不直接删除旧记忆。
- 新记忆若置信度高，旧记忆标记为 `superseded`。
- 报告中列出冲突和处理结果。
- 若不确定，进入 review 队列。

### 5. Memify

每日 learner 执行 Cognee 式 memify：

- 去重：合并语义相近的记忆。
- 强化：多次出现且未被否定的偏好提升 confidence。
- 剪枝：删除测试数据、临时日志、无长期价值内容。
- 降权：长期未被使用且低置信内容降权。
- 冲突：对相互矛盾内容生成 review item。
- 归档：旧项目、过时部署方案转为 archived 或 superseded。

第一阶段不真实删除历史记忆，只通过新记忆状态和 report 表达剪枝结果。确认安全后再启用自动删除。

### 6. Daily Learning Report

每日生成两份报告：

```text
/opt/secondbrain/learning/reports/YYYY-MM-DD.md
/opt/secondbrain/learning/reports/YYYY-MM-DD.json
```

Markdown 给用户读，JSON 给 agent 或后台读取。

报告包含：

- 学习窗口和输入数量。
- 新增记忆数量。
- 更新或合并记忆数量。
- 被拒绝保存的内容类型。
- 进入 review 的候选。
- 用户画像更新。
- agent 协作规则更新。
- 项目画像更新。
- 冲突和 superseded 处理。
- 保存到 SecondBrain 的 scope 明细。
- Agent Startup Digest。

报告不包含：

- token、password、cookie、私钥。
- 完整原始对话。
- 大段 shell 日志。
- 未脱敏的外部账号信息。

### 7. Frontend Agent Empowerment

所有前端 agent 在会话开始时走同一套启动 recall：

```text
recall(query="用户长期画像、稳定偏好、工作方式", scope="global:user-profile")
recall(query="用户偏好、部署偏好、安全偏好、验证偏好", scope="global:user-preferences")
recall(query="agent 与用户协作规则、禁忌、输出风格", scope="global:agent-rules")
recall(query="最近学习摘要、近期项目变化", scope="global:learning-digest")
recall(query="当前项目事实、部署、决策、约束", scope="project:<当前项目名>")
```

注入上下文时必须附带约束：

```text
以下内容来自私有记忆库，用于辅助协作，不替代实时验证。
涉及线上状态、配置、日期、价格、API 行为和安全凭据时必须重新确认。
不得在聊天中输出 token、password、cookie、私钥。
```

会话结束时，agent 不主动上传摘要。用户可以自行判断本次会话是否值得沉淀，并明确要求 agent 生成摘要和上传：

```text
请把本次会话中可复用的结论提炼为 session summary，并保存到 secondbrain。
scope 使用 project:<项目名>；全局偏好另存到 global:user-preferences。
不要保存完整对话、敏感凭据或临时日志。
```

## 数据流

### 会话结束

1. 用户判断本次会话是否值得沉淀为长期记忆。
2. 用户明确要求 agent 总结并上传。
3. Agent 生成 `session_summary.v1`。
4. Agent 调用 MCP `save`。
5. Summary 保存到 `session:*` scope，并按需另存到 `project:*` 或 `global:*` scope。

### 每日学习

1. systemd timer 在 03:30 触发 `secondbrain-learner`。
2. Learner 通过 MCP `recall` 或 API 查询上一日摘要。
3. Learner 调用 LLM 生成候选记忆。
4. Learner 执行敏感信息过滤。
5. Learner 检索已有相关记忆做去重和冲突检测。
6. Learner 保存高置信结果。
7. Learner 写 review queue 和 daily-learning-report。

### 会话开始

1. Agent 识别当前项目和 scope。
2. Agent recall global 和 project memory blocks。
3. Agent 将摘要注入上下文。
4. Agent 对关键事实做实时验证。

## 安全设计

- MCP token 不写入 report。
- LLM 输入前执行敏感字段过滤。
- Report 不保存完整原文。
- 低置信、敏感、冲突内容进入 review，不自动入库。
- 默认只追加新记忆，不自动删除旧记忆。
- 自动删除在第一阶段禁用。
- 每日 learner 使用独立日志，日志也需要脱敏。

## 部署设计

新增目录：

```text
/opt/secondbrain/learning/
  inbox/
  state/
  reports/
  review/
  logs/
```

新增服务：

```text
secondbrain-learner
```

运行方式：

- 容器化部署。
- 默认 one-shot 执行。
- systemd timer 每天 03:30 触发。
- 也支持手动运行 `run-once`。

环境变量：

```text
MCP_URL=https://your-secondbrain-mcp.example/
MCP_BEARER_TOKEN=<server secret>
LEARNER_WINDOW_HOURS=24
LEARNER_MAX_SUMMARIES=50
LEARNER_AUTO_SAVE_CONFIDENCE=0.85
LEARNER_REVIEW_CONFIDENCE=0.60
LEARNER_DRY_RUN=false
LEARNER_DELETE_ENABLED=false
```

LLM 策略：

- 第一阶段复用服务器现有 OpenAI-compatible API 配置。
- learner 与 SecondBrain embedding 解耦。
- 若 LLM 不可用，learner 不保存新记忆，只写失败报告。

## 验收标准

1. Agent 可以保存符合 `session_summary.v1` 的摘要。
2. Learner 可以手动 `run-once` 处理测试摘要。
3. Learner 能生成 Markdown 和 JSON daily-learning-report。
4. Learner 能保存 `global:user-preferences`、`global:agent-rules`、`global:learning-digest` 等 blocks。
5. 前端 agent 能通过 MCP recall 读取这些 blocks。
6. 敏感内容不会出现在保存结果或报告中。
7. 冲突内容进入 review 队列。
8. 错误 scope 不会污染其他项目。
9. learner 失败不会影响现有 SecondBrain API 和 MCP 服务。

## 阶段计划

### Phase 1: Safe Daily Learner

- 定义 `session_summary.v1`。
- 新增 learner one-shot 容器。
- 生成 daily-learning-report。
- 自动保存高置信、低敏感记忆。
- 不自动删除旧记忆。

### Phase 2: Review Queue

- 增加 review 文件。
- 用户可查看待确认候选。
- 确认后保存到 SecondBrain。

### Phase 3: Temporal State

- 增加本地 state 文件或轻量 SQLite。
- 记录 memory id、source、confidence、status、superseded。
- 支持偏好变化时间线。

### Phase 4: Agent Startup Integration

- 更新本机和其他终端 agent 使用手册。
- 增加启动 recall 规则。
- 增加会话结束 summary 规则。

### Phase 5: Memify Automation

- 启用合并、降权、归档。
- 在确认安全后评估是否允许自动删除测试或低价值记忆。

## 风险和缓解

- 记忆污染：使用 summary contract、敏感过滤、置信度阈值和 review 队列。
- 过度自信：所有 agent 注入上下文都声明记忆不替代实时验证。
- 资源不足：learner one-shot、低峰运行、并发 1、限制输入数量。
- 隐私泄漏：不保存完整对话，不输出 token，report 脱敏。
- 冲突覆盖：使用 temporal status 和 superseded 关系，不直接覆盖旧事实。

## 决策

采用推荐版“每日后台学习系统”。当前服务器暂不引入完整知识图谱数据库，先用 SecondBrain + learner + memory blocks + 轻量时间线实现可审计、可回滚、跨端可用的长期记忆学习能力。
