# SecondBrain Private Memory System

SecondBrain is a private memory layer for agent workflows. It gives local and remote agents one shared MCP endpoint for recall/save operations, plus a daily learner that turns user-approved session summaries into cleaner long-term memories.

The system is designed around one rule: conversations are not uploaded automatically. Agents save only distilled summaries when the user explicitly asks them to.

## Feature Highlights

- **One memory service for every agent:** Codex, terminal agents, remote workstations, and other HTTP MCP clients can read and write the same scoped memory store.
- **Markdown-first session ingest:** agents send their native Markdown through `secondbrain_session_save`; the server creates and validates the authorized `session_ingest.v1` envelope, content digest, session ID, and storage scope.
- **Explicit consent boundary:** calling the dedicated session tool is the authorization signal. Ordinary documents and project Markdown are never silently promoted into user memory.
- **Daily background learning:** a lightweight one-shot learner discovers new summaries, redacts sensitive values, calls an OpenAI-compatible model, classifies durable memories, and writes the results back through MCP.
- **Long-lived user context:** versioned memory blocks, a preference timeline, project context, agent rules, and a compiled `user_profile.v1` help new sessions quickly recover stable working context.
- **Quality controls:** confidence routing, scoped near-duplicate detection, conflict checks, processed-document tracking, recall evaluation, and alert files keep learning auditable.
- **Reliable incremental discovery:** MCP recall provides fast candidates while paginated document listing provides authoritative discovery; periodic full audits protect against stale cache state.
- **Deployment-friendly:** the MCP wrapper and learner are containerized, the learner runs on a systemd timer, and the storage/API backend remains replaceable through environment configuration.
- **Backward compatible:** hidden bare and `supermemory_*` aliases remain callable for older agents while new clients see only the `secondbrain_*` tool surface.

## Architecture at a Glance

```mermaid
flowchart LR
    A[Local and remote agents] -->|recall and approved saves| M[SecondBrain MCP]
    M --> S[Private document and vector store]
    T[Daily systemd timer] --> L[One-shot learner container]
    L -->|discover summaries| M
    L -->|redact and distill| P[OpenAI-compatible LLM]
    L -->|save durable memories| M
    L --> R[Reports, alerts, review queue]
    L --> B[Memory blocks and user profile]
    B -->|read-only profile| M
    M -->|scoped memory and profile| A
```

The LLM and embedding backend are deliberately decoupled. Deployments can use a local embedding sidecar while keeping the learner model configurable, or keep both services private when local resources allow.

## Agent Contract

At task start, recall only the scopes relevant to the current user and project. During the task, do not upload raw conversations. At task end, call `secondbrain_session_save` only after the user explicitly asks to preserve a distilled Markdown summary. Never store passwords, API keys, access tokens, cookies, private keys, or other credentials in SecondBrain.

## Components

- `mcp-wrapper/`: HTTP MCP wrapper exposing `secondbrain_*` tools and hidden legacy aliases for older agents.
- `secondbrain_learner/`: one-shot daily learner that reads approved summaries, filters sensitive content, writes reports, and saves high-confidence memories.
- `deploy/`: sample environment and systemd units for running the learner as a timer.
- `docs/`: user and agent operating manuals plus the original design/implementation notes.
- `tests/`: Python unit tests for the learner.

## MCP Tools

`tools/list` exposes only the new SecondBrain tool names:

- `secondbrain_recall`
- `secondbrain_save`
- `secondbrain_session_save`
- `secondbrain_forget`
- `secondbrain_profile`
- `secondbrain_document_search`
- `secondbrain_document_list`
- `secondbrain_document_get`
- `secondbrain_document_delete`
- `secondbrain_document_reprocess`
- `secondbrain_document_update_metadata`

The wrapper still accepts hidden legacy aliases such as `save`, `recall`, `document_list`, and older `supermemory_*` tool names for compatibility, but new agents should use `secondbrain_*`.

## Memory Workflow

1. At session start, the agent calls `secondbrain_recall` for profile, preferences, agent rules, recent digest, and project scope.
2. During the session, nothing is saved automatically.
3. At session end, the user may ask the agent to save a reusable summary. The agent may keep its native Markdown format.
4. The agent calls `secondbrain_session_save(content_markdown, scope, session_id)`. The MCP wrapper creates a server-authorized `session_ingest.v1` envelope.
5. The daily learner normalizes the Markdown into its internal `session_summary.v1` representation, extracts high-confidence safe candidate memories, writes a report, and saves durable memories back to SecondBrain.

Compatibility: existing agents may still send canonical `session_summary.v1` JSON with `secondbrain_save`. Markdown sent through `secondbrain_save` is automatically wrapped only when its scope starts with `session:`; ordinary project Markdown remains a knowledge document and is not learned as user memory.

Before saving, the learner performs lightweight quality checks:

- Batch dedupe collapses near-identical candidates in the same scope and keeps the highest-confidence candidate.
- Existing-memory dedupe compares high-confidence candidates with scoped recall results and skips candidates when a similar learned memory already exists.
- Local memory state updates `state/memory_blocks.json` and `state/preference_timeline.json` after real saves.
- Conflict checks route embedding-provider conflicts, such as local BGE sidecar versus Gemini embedding API, to review instead of auto-saving.

Skipped duplicates appear in the daily report as `deduped`; non-blocking recall problems appear as `warnings`.

Operational audit files are written on every run:

- `reports/YYYY-MM-DD.md` and `.json` include input summary IDs, MCP call counts, LLM usage, saved/review/rejected/deduped counts, warnings, and alerts.
- `review/YYYY-MM-DD.json` includes review and rejected items.
- `alerts/YYYY-MM-DD.json` is created only when learner errors, MCP errors, warnings, or unparsed remote summary candidates need attention.
- `state/processed_local_inbox.json` and `state/processed_remote_documents.json` prevent reprocessing approved summaries that have already been learned.
- `state/memory_blocks.json` tracks versioned user, agent, and project memory blocks with source summaries.
- `state/preference_timeline.json` keeps append-only preference history.
- `state/user_profile.json` is a derived `user_profile.v1` snapshot containing deduplicated user facts, preferences, agent rules, project context, and recent preference changes. It contains no raw conversations and is mounted read-only into the MCP wrapper.

The learner also performs a lightweight recall evaluation on every run. A failed case creates a `recall_eval_failed` alert and changes the run status to `warning`. Remote document discovery is incremental between periodic full audits (`LEARNER_FULL_AUDIT_DAYS`, default 7), so unchanged documents are not fetched repeatedly.

For production, start from `deploy/docker-compose.override.yml.example` so the MCP wrapper receives the learner state directory read-only and can serve `user_profile.v1` without calling the upstream API.

## Configuration

Copy the sample environment file and fill it with your own private values:

```bash
cp deploy/secondbrain-learner.env.example deploy/secondbrain-learner.env
```

Important variables:

```text
MCP_URL=https://your-secondbrain-mcp.example/
MCP_BEARER_TOKEN=replace-with-server-token
OPENAI_BASE_URL=https://your-openai-compatible-endpoint.example
OPENAI_API_KEY=replace-with-provider-key
OPENAI_MODEL=replace-with-model-name
```

Never commit real tokens, passwords, API keys, cookie values, private keys, or production `.env` files.

## Local Checks

Run Python tests:

```bash
python -m unittest discover -v
```

Run MCP wrapper tests:

```bash
node --test mcp-wrapper/server.test.js
```

Run the learner once in dry-run mode:

```bash
LEARNER_DRY_RUN=true python -m secondbrain_learner run-once
```

Run recall evaluation:

```bash
python -m secondbrain_learner eval-recall
```

## Deployment Notes

The included systemd units run the learner as a Docker one-shot:

```bash
sudo systemctl enable --now secondbrain-learner.timer
sudo systemctl status secondbrain-learner.timer --no-pager
```

The MCP wrapper can be built separately:

```bash
docker build -t secondbrain-mcp-wrapper:latest mcp-wrapper
```

The core storage/API service is intentionally deployment-specific. Point `SECONDBRAIN_API_URL` or `SUPERMEMORY_API_URL` at your compatible backend.

## License

SecondBrain is released under the Apache License 2.0. See `LICENSE`.

## Public Release Checklist

- Replace all example domains with your own deployment values outside git.
- Keep real `.env` files ignored.
- Run the Python and Node test suites.
- Scan the diff before pushing.
- Confirm the Apache-2.0 license is appropriate for your release.
