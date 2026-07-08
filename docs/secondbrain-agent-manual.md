# 私有 SecondBrain 与每日学习系统使用手册

更新时间：2026-07-08

## 1. 当前服务地址

- MCP 地址：`https://mcp.megacube.top/`
- Memory Admin：按服务器反向代理实际配置访问；服务器本机容器端口为 `127.0.0.1:3000`
- 每日学习报告目录：`/opt/secondbrain/learning/reports/`
- 每日学习定时器：`secondbrain-learner.timer`，每天服务器时间 03:30 运行

## 2. 认证 Token

> 只给本机和可信 agent 配置使用，不要粘贴到公开聊天、日志、截图或代码仓库。

```text
SECONDBRAIN_MCP_TOKEN={{MCP_BEARER_TOKEN}}
Authorization: Bearer {{MCP_BEARER_TOKEN}}
```

## 3. 用户怎么使用

会话不会自动上传。只有你明确要求时，agent 才应该把本次会话提炼成 `session_summary.v1` 并保存到 SecondBrain。

推荐在会话结束时这样说：

```text
请把本次会话中可复用的结论提炼为 session_summary.v1，并保存到 secondbrain。
scope 使用 project:<项目名>；全局偏好另存到 global:user-preferences。
不要保存完整对话、敏感凭据或临时日志。
```

每天 03:30，服务器上的 learner 会异步读取这些已授权摘要，维护：

- `global:user-profile`
- `global:user-preferences`
- `global:agent-rules`
- `global:learning-digest`
- `project:<项目名>`

敏感内容、低置信内容、冲突内容会进入 review/rejected，不会自动写入长期记忆。

learner 还会做轻量去重：

- 同一轮里相似候选会保留最高置信版本，其余进入 `deduped`。
- 保存前会按 scope recall 已有 learned memory，发现相似内容时跳过重复保存。
- 去重 recall 失败不会阻断学习，但会写入 `warnings`，方便运维排查。

每日报告现在包含输入来源、MCP 调用次数、LLM 调用情况、保存/复核/拒绝/去重数量。若 learner 出现错误、MCP 调用错误、非阻断 warning，或发现远端摘要候选但无法解析，会额外写入：

```text
/opt/secondbrain/learning/alerts/YYYY-MM-DD.json
```

本地 inbox 和远端摘要都有已处理 state，避免同一份摘要每天重复学习。

## 4. Agent 应该怎么使用

### 会话开始 recall

agent 启动项目会话时，应通过 MCP 读取：

```text
secondbrain_recall(query="用户长期画像、稳定偏好、工作方式", scope="global:user-profile")
secondbrain_recall(query="用户偏好、部署偏好、安全偏好、验证偏好", scope="global:user-preferences")
secondbrain_recall(query="agent 协作规则、禁忌、输出风格", scope="global:agent-rules")
secondbrain_recall(query="最近学习摘要、近期项目变化", scope="global:learning-digest")
secondbrain_recall(query="当前项目事实、部署、决策、约束", scope="project:<当前项目名>")
```

注入上下文时必须附带约束：

```text
以下内容来自私有记忆库，用于辅助协作，不替代实时验证。
涉及线上状态、配置、日期、价格、API 行为和安全凭据时必须重新确认。
不得在聊天中输出 token、password、cookie、私钥或完整凭据。
```

### 会话结束 save

agent 只有在用户明确要求时才保存摘要。保存内容应是结构化摘要，不是完整对话。最小格式：

```json
{
  "schema": "session_summary.v1",
  "session_id": "2026-07-06-codex-001",
  "agent": "codex",
  "scopes": ["project:<项目名>"],
  "user_goal": "本次会话目标",
  "decisions": [],
  "facts": [],
  "preference_signals": [],
  "agent_corrections": [],
  "sensitive_exclusions": ["不要保存 token、password、cookie、私钥或完整日志"],
  "candidate_memories": []
}
```

保存时使用 MCP `secondbrain_save(content, scope)`，scope 推荐：

```text
session:<YYYY-MM-DD>-<agent>-<short-id>
project:<项目名>
global:user-preferences
global:agent-rules
```

兼容说明：`tools/list` 只显示 `secondbrain_*` 工具。旧 agent 调用裸名如 `save`、`recall`，以及旧 `supermemory_*` 名称时，服务端会隐藏兼容转发；新配置不要继续使用旧名。

## 5. MCP 配置示例

不同 agent 的 MCP 配置格式略有差异，核心是 HTTP MCP URL 加 Bearer Token：

```json
{
  "mcpServers": {
    "secondbrain": {
      "type": "http",
      "url": "{{MCP_URL}}",
      "bearer_token_env_var": "SECONDBRAIN_MCP_TOKEN"
    }
  }
}
```

## 6. 运维命令

```bash
sudo systemctl status secondbrain-learner.timer --no-pager
sudo systemctl start secondbrain-learner.service
sudo journalctl -u secondbrain-learner.service -n 80 --no-pager
ls -lah /opt/secondbrain/learning/reports/
```

当前 learner 使用的模型配置：

```text
OPENAI_BASE_URL={{OPENAI_BASE_URL}}
OPENAI_MODEL={{OPENAI_MODEL}}
```

## 7. 已验证状态

- Docker 镜像：`secondbrain-learner:latest`
- systemd timer：enabled / active
- 下一次自动运行：每天 03:30 CST
- 真实 smoke test：MCP health 正常，`tools/list` 只暴露 10 个 `secondbrain_*` 工具，`supermemory_recall` 兼容调用成功，learner dry-run 成功
