# SecondBrain Learner Idle Discovery Status Design

## Problem

The daily learner currently emits `summary_candidates_unparsed` whenever recall returns candidates but no new session summaries are loaded. Recall is semantic, so learned memories that mention `session_summary.v1` can be returned even when their actual schema is `learned_memory.v1`.

On 2026-07-12 and 2026-07-13, the learner ran successfully and scanned all documents. The server contained four `session_summary.v1` documents, and all four were already present in `processed_remote_documents.json`. There were no unprocessed authorized summaries. The run was therefore a normal idle run, but the report incorrectly presented it as a parsing warning.

## Chosen Approach

Add explicit discovery accounting and distinguish a normal idle run from a real parsing failure.

The learner will continue to use recall as a fast candidate source and `secondbrain_document_list` as the authoritative complete scan. It will record discovery counts in the report and derive run status from the authoritative result.

## Report Contract

Each report will include:

```json
{
  "run_status": "idle",
  "discovery": {
    "recall_candidates": 10,
    "listed_documents": 66,
    "session_summaries_found": 4,
    "session_summaries_processed": 4,
    "session_summaries_pending": 0,
    "session_summaries_unparsed": 0
  }
}
```

`run_status` values are:

- `learned`: at least one authorized summary was loaded and processed.
- `idle`: discovery completed successfully, but no unprocessed authorized summary existed.
- `warning`: discovery completed, but at least one document had credible session-summary evidence and could not be parsed.
- `error`: the run contains learner errors or authoritative document discovery failed.

Existing report fields remain compatible.

## Parsing Warning Rule

A semantic recall hit alone is not evidence of a parsing failure.

`summary_candidates_unparsed` is emitted only when a document contains credible session-summary evidence but cannot be parsed as a valid `session_summary.v1`. A successfully parsed document with another schema is a normal false-positive recall hit and does not increment the unparsed count.

The full document-list scan remains authoritative. A document that is already recorded in `processed_remote_documents.json` contributes to `session_summaries_processed`, not to pending work or warnings.

## Failure Handling

- Recall failure remains non-fatal because the document-list scan can still discover summaries.
- Document-list failure makes discovery incomplete and sets `run_status` to `error`.
- Individual document retrieval failures are counted as unparsed only when the listing or available document data provides credible session-summary evidence; otherwise they remain MCP errors.
- No new summary is a normal operational state and produces no alert file.

## Tests

1. All session summaries already processed: report is `idle`, pending and unparsed counts are zero, and no parsing alert is emitted.
2. Credible session summary cannot be parsed: report is `warning`, unparsed count is non-zero, and `summary_candidates_unparsed` is emitted.
3. New valid session summary: report is `learned`, the summary reaches the LLM and save pipeline, and its document ID is marked processed after a successful non-dry run.

The full Python test suite and the existing MCP wrapper tests must remain green.

## Deployment Verification

After rebuilding `secondbrain-learner:latest` and restarting the timer configuration if needed:

1. Run a dry-run with no new summaries and verify `run_status=idle` with no alert.
2. Run the formal learner once and verify it exits successfully without writing duplicate memories.
3. Confirm the timer remains enabled for 03:30 Asia/Shanghai.
4. Confirm the deployed image contains the new discovery fields and matches the deployed source hash.

