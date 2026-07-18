# 私有 SecondBrain 与每日学习系统使用手册

更新时间：2026-07-18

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

会话不会自动上传。只有你明确要求时，agent 才应该把本次会话整理成 Markdown，并通过 `secondbrain_session_save` 保存。服务端负责转换为标准记忆摘要。

推荐在会话结束时这样说：

```text
请把本次会话中可复用的结论整理为 Markdown，并通过 secondbrain_session_save 保存到 SecondBrain。
scope 使用 project:<项目名>，不需要手工编写 JSON schema。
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

agent 只有在用户明确要求时才保存摘要。推荐保留 Agent 原生 Markdown：

```markdown
# 会话摘要

## 用户目标
- 本次会话目标

## 决策
- 已确认的决定

## 事实
- 已验证事实

## 用户偏好
- 可长期复用的偏好
```

调用方式：

```text
secondbrain_session_save(
  content_markdown="<上述 Markdown>",
  scope="project:<项目名>",
  session_id="<日期-agent-短标识>"
)
```

服务端会写入受控的 `session_ingest.v1` 信封，其中 `user_authorized=true` 和 `ingest_id` 由服务端生成，Agent 无须自行拼装。不要手工构造 `session_ingest.v1` 再调用 `secondbrain_save`；该格式只接受 `secondbrain_session_save`。兼容旧 Agent：规范的 `session_summary.v1` 仍可通过 `secondbrain_save` 保存；普通 Markdown 只有在 scope 为 `session:*` 时才会自动包装。

scope 推荐：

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
- 真实 smoke test：MCP health 正常，`tools/list` 只暴露 11 个 `secondbrain_*` 工具，旧别名兼容调用成功，learner dry-run 成功
