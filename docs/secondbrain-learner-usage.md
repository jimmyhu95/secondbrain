# SecondBrain Learner Usage

The daily SecondBrain learner only learns from user-approved summaries. It does not read or upload full conversations by itself. Agents may submit native Markdown through `secondbrain_session_save`; the server normalizes it into the internal memory schema.

## User Workflow

At the end of a useful session, ask the agent:

```text
请把本次会话中可复用的结论整理为 Markdown，并通过 secondbrain_session_save 保存。
scope 使用 project:<项目名>；由 SecondBrain 服务端负责转换为可学习摘要。
不要保存完整对话、敏感凭据或临时日志。
```

Calling `secondbrain_session_save` is the authorization signal. Existing canonical `session_summary.v1` JSON remains supported for older agents.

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

## Local Learning State

The learner keeps lightweight audit state under:

```text
/opt/secondbrain/learning/state/
```

Important files:

- `processed_local_inbox.json`: local inbox summaries that have already been learned.
- `processed_remote_documents.json`: remote session-summary document IDs that have already been learned.
- `memory_blocks.json`: stable memory blocks such as `global:user-preferences`, `global:agent-rules`, and `project:secondbrain`, including versions and sources.
- `preference_timeline.json`: append-only preference history with source sessions.
- `user_profile.json`: compiled `user_profile.v1` snapshot exposed by the local `secondbrain_profile` MCP tool; it contains only derived active entries and provenance.

Every run also performs four fixed recall health checks and writes the result into the daily report. A partial result creates an alert. Remote documents are scanned incrementally and receive a full audit every 7 days (`LEARNER_FULL_AUDIT_DAYS=7` by default).

High-confidence memory candidates are checked against this state before saving. If a candidate conflicts with an existing embedding-provider decision, it goes to the review queue instead of being auto-saved.

## Recall Evaluation

Run a lightweight recall health check:

```bash
python -m secondbrain_learner eval-recall
```

It asks fixed questions about the MCP address, auto-upload rule, deployment location, and user preferences, then prints JSON with pass/fail results. This is a diagnostic check for agents and operators; it does not write new memories.
