# Learner Idle Discovery Status Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Distinguish normal no-new-summary runs from real session-summary parsing failures and expose authoritative discovery statistics in SecondBrain daily reports.

**Architecture:** Keep semantic recall as an optional fast path, but make paged `secondbrain_document_list` plus `document_get` the authoritative discovery pass. Cache document inspection by ID, classify valid session summaries separately from other schemas and malformed summary evidence, then derive `run_status` and alerts from those authoritative counts.

**Tech Stack:** Python 3 standard library, `unittest`, Docker, systemd, JSON MCP client.

---

### Task 1: Add failing learner behavior tests

**Files:**
- Modify: `tests/test_learner.py`

- [ ] **Step 1: Add a helper for already-processed document IDs**

Add a small test helper that writes `state/processed_remote_documents.json` so tests exercise the real persisted-state behavior.

```python
def write_processed_remote_documents(data_dir, document_ids):
    state_dir = Path(data_dir) / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "processed_remote_documents.json").write_text(
        json.dumps(document_ids),
        encoding="utf-8",
    )
```

- [ ] **Step 2: Add the normal idle-run regression test**

Create a document list containing one valid `session_summary.v1` whose ID is already processed and one `learned_memory.v1` recall false positive. Seed a stale alert file for the report date. Assert:

```python
self.assertEqual(report["run_status"], "idle")
self.assertEqual(report["input_count"], 0)
self.assertEqual(report["discovery"]["recall_candidates"], 1)
self.assertEqual(report["discovery"]["session_summaries_found"], 1)
self.assertEqual(report["discovery"]["session_summaries_processed"], 1)
self.assertEqual(report["discovery"]["session_summaries_pending"], 0)
self.assertEqual(report["discovery"]["session_summaries_unparsed"], 0)
self.assertEqual(report["alerts"], [])
self.assertFalse(alert_path.exists())
```

- [ ] **Step 3: Add the malformed credible-summary regression test**

Create a list item titled `session summary` whose full document contains a truncated JSON string beginning with `{"schema":"session_summary.v1"`. Assert:

```python
self.assertEqual(report["run_status"], "warning")
self.assertEqual(report["discovery"]["session_summaries_unparsed"], 1)
self.assertEqual(report["alerts"][0]["code"], "summary_candidates_unparsed")
```

- [ ] **Step 4: Extend the valid new-summary test**

Extend `test_discovers_remote_session_summaries_from_document_list_when_recall_returns_false_positives` to assert:

```python
self.assertEqual(report["run_status"], "learned")
self.assertEqual(report["discovery"]["session_summaries_found"], 1)
self.assertEqual(report["discovery"]["session_summaries_pending"], 1)
self.assertEqual(report["discovery"]["session_summaries_unparsed"], 0)
processed = json.loads((Path(tmp) / "state" / "processed_remote_documents.json").read_text(encoding="utf-8"))
self.assertIn("summary-list-1", processed)
```

- [ ] **Step 5: Run the three tests and verify RED**

Run:

```powershell
python -m unittest `
  tests.test_learner.MemoryLearnerTest.test_reports_idle_when_all_session_summaries_are_already_processed `
  tests.test_learner.MemoryLearnerTest.test_warns_when_credible_session_summary_cannot_be_parsed `
  tests.test_learner.MemoryLearnerTest.test_discovers_remote_session_summaries_from_document_list_when_recall_returns_false_positives -v
```

Expected: failures because `run_status` and `discovery` do not exist and stale alert files are not removed.

### Task 2: Implement authoritative discovery accounting

**Files:**
- Modify: `secondbrain_learner/learner.py`

- [ ] **Step 1: Reset discovery state for every run**

Initialize a report-ready dictionary and per-run sets/cache in both `__init__` and `_reset_run_state`:

```python
self._discovery = {
    "recall_candidates": 0,
    "listed_documents": 0,
    "session_summaries_found": 0,
    "session_summaries_processed": 0,
    "session_summaries_pending": 0,
    "session_summaries_unparsed": 0,
}
self._document_list_complete = True
self._inspected_remote_documents = {}
self._found_session_document_ids = set()
self._processed_session_document_ids = set()
self._pending_session_document_ids = set()
self._unparsed_session_document_ids = set()
```

- [ ] **Step 2: Add cached document classification**

Replace the parse-only document loader with an inspection helper returning `(summary, classification)`, where classification is `session_summary`, `other_schema`, `unparsed_summary`, `unclassified`, or `get_error`.

The helper must:

```python
for key in ("content", "raw", "summary"):
    parsed = _parse_json_object(document.get(key))
    if parsed and parsed.get("schema") == "session_summary.v1":
        return parsed, "session_summary"
    if parsed and parsed.get("schema"):
        saw_other_schema = True
```

If another valid schema was found, return `other_schema` even when its content mentions `session_summary.v1`. Only return `unparsed_summary` when no valid schema exists and the list item or raw document values contain credible summary evidence.

- [ ] **Step 3: Make document-list scanning authoritative**

For every unique listed item:

```python
self._discovery["listed_documents"] += 1
summary, classification = self._inspect_remote_document(document_id, item)
if classification == "session_summary":
    self._found_session_document_ids.add(document_id)
    if document_id in processed_documents:
        self._processed_session_document_ids.add(document_id)
    else:
        self._pending_session_document_ids.add(document_id)
        # Add the summary once to the learner input.
elif classification == "unparsed_summary":
    self._unparsed_session_document_ids.add(document_id)
```

If paged listing raises, set `_document_list_complete = False` and preserve the MCP error count.

- [ ] **Step 4: Keep recall as a non-authoritative fast path**

Set `recall_candidates` from the number of recall results. Valid summaries may still load early, but recall false positives must not increment the unparsed counter. The list pass must inspect/count documents even when their IDs were seen by recall, while the cache prevents duplicate `document_get` calls and duplicate input loading.

- [ ] **Step 5: Finalize discovery and run status in the report**

Before returning the report, copy set lengths into `_discovery` and derive status:

```python
report["discovery"] = dict(self._discovery)
if report["errors"] or not self._document_list_complete:
    report["run_status"] = "error"
elif report["discovery"]["session_summaries_unparsed"]:
    report["run_status"] = "warning"
elif report["input_count"]:
    report["run_status"] = "learned"
else:
    report["run_status"] = "idle"
```

- [ ] **Step 6: Generate precise alerts and remove stale alert files**

Change `summary_candidates_unparsed` to use `report["discovery"]["session_summaries_unparsed"]`. In `_write_outputs`, remove an existing same-date alert file when the new run has no alerts:

```python
alert_path = alerts_dir / f"{date}.json"
if alerts:
    alert_path.write_text(..., encoding="utf-8")
else:
    alert_path.unlink(missing_ok=True)
```

- [ ] **Step 7: Run the focused tests and verify GREEN**

Run the same command from Task 1. Expected: all three tests pass.

### Task 3: Render discovery status in Markdown reports

**Files:**
- Modify: `tests/test_reports.py`
- Modify: `secondbrain_learner/reports.py`

- [ ] **Step 1: Write a failing Markdown report test**

Add a report with `run_status="idle"` and discovery counts, then assert:

```python
self.assertIn("Run status: idle", md)
self.assertIn("Listed documents: 66", md)
self.assertIn("Session summaries processed: 4", md)
self.assertIn("Session summaries pending: 0", md)
self.assertIn("Session summaries unparsed: 0", md)
```

- [ ] **Step 2: Run the report test and verify RED**

Run:

```powershell
python -m unittest tests.test_reports.ReportsTest.test_renders_run_status_and_discovery_counts -v
```

Expected: FAIL because the Markdown renderer does not include these fields.

- [ ] **Step 3: Add status and discovery lines to the report renderer**

Add `Run status` to Overview and a `Discovery` section containing recall candidates, listed documents, found, processed, pending, and unparsed summary counts. Use `.get(..., 0)` defaults so older report payloads remain renderable.

- [ ] **Step 4: Run the report test and verify GREEN**

Run the command from Step 2. Expected: PASS.

### Task 4: Local verification and commit

**Files:**
- Modify: `tests/test_learner.py`
- Modify: `tests/test_reports.py`
- Modify: `secondbrain_learner/learner.py`
- Modify: `secondbrain_learner/reports.py`

- [ ] **Step 1: Run all Python tests**

```powershell
python -m unittest discover -v
```

Expected: all tests pass.

- [ ] **Step 2: Run MCP wrapper tests**

```powershell
node --test mcp-wrapper/server.test.js
```

Expected: all tests pass.

- [ ] **Step 3: Compile Python sources and check the diff**

```powershell
python -m compileall secondbrain_learner tests
git diff --check
git status --short
```

Expected: compilation succeeds and only intended files are modified.

- [ ] **Step 4: Commit the implementation**

```powershell
git add secondbrain_learner/learner.py secondbrain_learner/reports.py tests/test_learner.py tests/test_reports.py
git commit -m "Fix learner idle discovery reporting"
```

### Task 5: Back up, deploy, and verify production

**Files:**
- Deploy source to: `/opt/secondbrain/learning/app`
- Build image: `secondbrain-learner:latest`
- Back up to: `/opt/secondbrain/backups/<timestamp>-learner-idle-discovery-status`

- [ ] **Step 1: Create a server backup**

Back up the current learner source, image metadata, unit files, reports, alerts, and state before changing production.

- [ ] **Step 2: Upload the committed learner source and tests**

Transfer only the intended changed files plus the plan/spec documentation. Preserve the production environment file and state directories.

- [ ] **Step 3: Run server tests before rebuilding**

```bash
cd /opt/secondbrain/learning/app
python3 -m unittest discover -v
```

Expected: all Python tests pass on the server.

- [ ] **Step 4: Rebuild the learner image**

```bash
docker build -t secondbrain-learner:latest /opt/secondbrain/learning/app
```

Expected: build succeeds and image creation time is current.

- [ ] **Step 5: Run a production dry-run with current state**

Run the image with `LEARNER_DRY_RUN=true` and the production data mount. Expected report fields:

```text
run_status=idle
session_summaries_found=4
session_summaries_processed=4
session_summaries_pending=0
session_summaries_unparsed=0
alerts=[]
```

- [ ] **Step 6: Run the formal systemd service once**

```bash
systemctl start secondbrain-learner.service
systemctl show secondbrain-learner.service -p Result -p ExecMainStatus
```

Expected: `Result=success`, `ExecMainStatus=0`, no duplicate saves, and the same `idle` discovery result.

- [ ] **Step 7: Verify production artifacts and schedule**

Confirm the current-day JSON report contains `run_status=idle`, the stale alert file is absent, source and image hashes match, and `secondbrain-learner.timer` remains active with the next trigger at 03:30 Asia/Shanghai.

