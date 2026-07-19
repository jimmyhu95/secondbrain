# Markdown Session Ingest Design

Date: 2026-07-18

## Problem

Agents commonly produce Markdown summaries, while the daily learner previously accepted only documents containing `session_summary.v1` JSON. Valid user-approved Markdown therefore entered the document store but was never eligible for memory learning.

## Decision

SecondBrain owns format normalization. Agents express memory intent by calling `secondbrain_session_save`; the MCP wrapper stores a server-controlled `session_ingest.v1` envelope containing the original Markdown. The daily learner validates and normalizes that envelope into its internal `session_summary.v1` representation before distillation.

Calling the dedicated tool is the authorization signal. The wrapper, not the Agent, sets `user_authorized=true`.

## Compatibility

- Canonical `session_summary.v1` JSON sent through `secondbrain_save` remains supported.
- `session_ingest.v1` is server-managed; callers cannot submit that envelope through `secondbrain_save`.
- Markdown sent through `secondbrain_save` is auto-wrapped only when scope starts with `session:`.
- Ordinary Markdown in `project:*` or other scopes remains a knowledge document and is not treated as user memory.
- Bare and `supermemory_*` aliases remain hidden but callable through existing name normalization.

## Ingest Envelope

```json
{
  "schema": "session_ingest.v1",
  "source_format": "markdown",
  "user_authorized": true,
  "session_id": "2026-07-18-codex-example",
  "scopes": ["project:secondbrain"],
  "content_markdown": "# Session Summary ...",
  "ingest_id": "sha256(content_markdown)"
}
```

The wrapper computes `ingest_id` as the SHA-256 digest of the stored Markdown. The learner requires a matching 64-character hexadecimal digest before it will normalize the document.

## Learner Behavior

1. Validate authorization, source format, session ID, scopes, the 50,000-character limit, and the content digest.
2. Parse common Markdown headings for goals, decisions, facts, preferences, and Agent corrections.
3. Preserve redacted Markdown in `source_markdown` for the existing LLM distiller.
4. Route resulting candidates through existing sensitivity, confidence, conflict, and deduplication checks.
5. Report normalized Markdown ingest counts and mark the source document processed only after a successful formal run.

## Failure Handling

Invalid or unauthorized envelopes are classified as unparsed session summaries and create the existing `summary_candidates_unparsed` alert. A `session_id` that conflicts with a `session:<id>` storage scope is rejected at the wrapper boundary. Raw conversations, ordinary documents, and documents without an explicit memory-intent signal are never promoted automatically.
