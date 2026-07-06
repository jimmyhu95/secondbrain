# SecondBrain Learner Usage

The daily SecondBrain learner only learns from user-approved summaries. It does not read or upload full conversations by itself.

## User Workflow

At the end of a useful session, ask the agent:

```text
请把本次会话中可复用的结论提炼为 session_summary.v1，并保存到 secondbrain。
scope 使用 project:<项目名>；全局偏好另存到 global:user-preferences。
不要保存完整对话、敏感凭据或临时日志。
```

## Agent Startup Recall

At the start of a session, agents should recall:

- `global:user-profile`
- `global:user-preferences`
- `global:agent-rules`
- `global:learning-digest`
- `project:<当前项目名>`

Memory is context, not truth. Agents must re-verify live server state, dates, prices, API behavior, and credentials.

## Server Operations

Manual run:

```bash
sudo systemctl start secondbrain-learner.service
```

Timer status:

```bash
sudo systemctl status secondbrain-learner.timer --no-pager
systemctl list-timers --all | grep secondbrain-learner
```

Reports live under:

```text
/opt/secondbrain/learning/reports/
```
