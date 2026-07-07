# Daily SecondBrain Learner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and deploy a one-shot daily SecondBrain learner that reads user-approved session summaries, distills safe long-term memory candidates, writes daily reports, and saves high-confidence memories back to SecondBrain.

**Architecture:** Add a small Python standard-library service under `secondbrain_learner/`. It talks to the existing public MCP endpoint for recall/save, uses an OpenAI-compatible chat completions endpoint for distillation, writes local state/reports/review files, and runs as a Docker one-shot triggered by a systemd timer.

**Tech Stack:** Python 3.12 standard library, `unittest`, Docker, systemd timer, existing SecondBrain MCP HTTP JSON-RPC.

---

## File Map

- Create `secondbrain_learner/config.py`: environment parsing and path creation.
- Create `secondbrain_learner/mcp_client.py`: JSON-RPC client for MCP `tools/call`.
- Create `secondbrain_learner/sanitize.py`: sensitive content detection and redaction.
- Create `secondbrain_learner/llm.py`: OpenAI-compatible chat completions client.
- Create `secondbrain_learner/reports.py`: Markdown/JSON report rendering.
- Create `secondbrain_learner/learner.py`: orchestration for loading summaries, distilling candidates, review routing, saving memories.
- Create `secondbrain_learner/cli.py`: `run-once` command.
- Create `secondbrain_learner/__main__.py`: module entrypoint.
- Create `tests/test_sanitize.py`, `tests/test_reports.py`, `tests/test_learner.py`: TDD coverage.
- Create `Dockerfile.secondbrain-learner`: container image.
- Create `deploy/secondbrain-learner.env.example`: non-secret environment reference.
- Create `deploy/secondbrain-learner.service`, `deploy/secondbrain-learner.timer`: systemd units.
- Create `docs/secondbrain-learner-usage.md`: user and agent operation notes.

## Task 1: Sensitive Content Guard

**Files:**
- Create: `secondbrain_learner/sanitize.py`
- Test: `tests/test_sanitize.py`

- [ ] **Step 1: Write the failing tests**

```python
import unittest

from secondbrain_learner.sanitize import redact_sensitive, sensitivity_reasons


class SanitizeTest(unittest.TestCase):
    def test_redacts_common_secret_shapes(self):
        text = "token=abc123 OPENAI_API_KEY=example-api-key-value password: example-password cookie=example-cookie-value"
        redacted = redact_sensitive(text)
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("example-api-key-value", redacted)
        self.assertNotIn("example-password", redacted)
        self.assertIn("token=REDACTED", redacted)
        self.assertIn("OPENAI_API_KEY=REDACTED", redacted)

    def test_reports_sensitive_reasons(self):
        reasons = sensitivity_reasons("private_key=abc\nAuthorization: Bearer secret")
        self.assertIn("secret-like field", reasons)
        self.assertIn("bearer token", reasons)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the test to verify RED**

Run: `python -m unittest tests.test_sanitize -v`

Expected: FAIL because `secondbrain_learner.sanitize` does not exist.

- [ ] **Step 3: Implement minimal sanitizer**

Create `secondbrain_learner/sanitize.py` with regex-based redaction for key/token/password/cookie/secret/private_key and bearer tokens.

- [ ] **Step 4: Run the test to verify GREEN**

Run: `python -m unittest tests.test_sanitize -v`

Expected: 2 tests pass.

## Task 2: Report Rendering

**Files:**
- Create: `secondbrain_learner/reports.py`
- Test: `tests/test_reports.py`

- [ ] **Step 1: Write the failing tests**

```python
import json
import unittest

from secondbrain_learner.reports import render_markdown_report, report_to_json


class ReportsTest(unittest.TestCase):
    def test_renders_report_without_sensitive_values(self):
        report = {
            "date": "2026-07-06",
            "window_hours": 24,
            "input_count": 1,
            "saved": [{"scope": "global:user-preferences", "type": "preference", "content": "pref", "confidence": 0.91}],
            "review": [{"reason": "secret-like field", "content": "token=abc"}],
            "rejected": [{"reason": "bearer token", "content": "Authorization: Bearer abc"}],
            "startup_digest": ["Agent must verify server state."],
        }
        md = render_markdown_report(report)
        self.assertIn("Daily Learning Report", md)
        self.assertIn("global:user-preferences", md)
        self.assertIn("Agent Startup Digest", md)
        self.assertNotIn("token=abc", md)
        self.assertNotIn("Bearer abc", md)

    def test_json_report_is_serializable(self):
        payload = report_to_json({"date": "2026-07-06", "saved": []})
        self.assertEqual(json.loads(payload)["date"], "2026-07-06")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run RED**

Run: `python -m unittest tests.test_reports -v`

Expected: FAIL because `secondbrain_learner.reports` does not exist.

- [ ] **Step 3: Implement report renderer**

Create Markdown and JSON helpers that redact sensitive values before rendering.

- [ ] **Step 4: Run GREEN**

Run: `python -m unittest tests.test_reports -v`

Expected: 2 tests pass.

## Task 3: Learner Orchestration

**Files:**
- Create: `secondbrain_learner/config.py`
- Create: `secondbrain_learner/mcp_client.py`
- Create: `secondbrain_learner/llm.py`
- Create: `secondbrain_learner/learner.py`
- Test: `tests/test_learner.py`

- [ ] **Step 1: Write the failing orchestration tests**

Tests should use fake MCP and fake LLM objects. They must verify:

- high-confidence safe candidates are saved through MCP `save`;
- sensitive candidates go to review and are not saved;
- reports are written to Markdown and JSON paths;
- dry-run writes reports but does not call save.

- [ ] **Step 2: Run RED**

Run: `python -m unittest tests.test_learner -v`

Expected: FAIL because learner modules do not exist.

- [ ] **Step 3: Implement config and clients**

`config.py` should parse env variables:

- `MCP_URL`
- `MCP_BEARER_TOKEN`
- `OPENAI_BASE_URL`
- `OPENAI_API_KEY`
- `OPENAI_MODEL`
- `LEARNER_DATA_DIR`
- `LEARNER_WINDOW_HOURS`
- `LEARNER_AUTO_SAVE_CONFIDENCE`
- `LEARNER_REVIEW_CONFIDENCE`
- `LEARNER_DRY_RUN`
- `LEARNER_MAX_SUMMARIES`

`mcp_client.py` should support `call_tool(name, arguments)`, `save(content, scope)`, `recall(query, scope=None)`, and `document_list()`.

`llm.py` should call `/v1/chat/completions`, require JSON output, and return parsed candidates.

- [ ] **Step 4: Implement learner**

`MemoryLearner.run_once()` should:

1. ensure data directories exist;
2. load local inbox `*.json` / `*.jsonl` summaries;
3. recall remote summaries with query `session_summary.v1`;
4. distill candidates with the LLM;
5. redact and route sensitive or low-confidence candidates to review;
6. save high-confidence candidates to MCP unless dry-run;
7. write report files.

- [ ] **Step 5: Run GREEN**

Run: `python -m unittest tests.test_learner -v`

Expected: orchestration tests pass.

## Task 4: CLI and Container Assets

**Files:**
- Create: `secondbrain_learner/cli.py`
- Create: `secondbrain_learner/__main__.py`
- Create: `Dockerfile.secondbrain-learner`
- Create: `deploy/secondbrain-learner.env.example`
- Create: `deploy/secondbrain-learner.service`
- Create: `deploy/secondbrain-learner.timer`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write failing CLI test**

The test should run `python -m secondbrain_learner --help` and expect exit code 0 with `run-once` in stdout.

- [ ] **Step 2: Run RED**

Run: `python -m unittest tests.test_cli -v`

Expected: FAIL before CLI exists.

- [ ] **Step 3: Implement CLI**

`python -m secondbrain_learner run-once` should execute the learner. `--dry-run` should override env dry-run.

- [ ] **Step 4: Add deployment files**

Systemd service should run:

```ini
ExecStart=/usr/bin/docker run --rm --name secondbrain-learner --env-file /opt/secondbrain/learning/secondbrain-learner.env -v /opt/secondbrain/learning:/data/learning secondbrain-learner:latest run-once
```

Timer should run daily at 03:30 Asia/Shanghai server time.

- [ ] **Step 5: Run CLI test**

Run: `python -m unittest tests.test_cli -v`

Expected: CLI test passes.

## Task 5: Full Local Verification

**Files:** all created files.

- [ ] **Step 1: Run the full unit test suite**

Run: `python -m unittest discover -v`

Expected: all tests pass.

- [ ] **Step 2: Run a dry-run command with local inbox**

Run:

```powershell
$env:LEARNER_DATA_DIR="$PWD\.tmp-learning"
$env:LEARNER_DRY_RUN="true"
python -m secondbrain_learner run-once --dry-run
```

Expected: report files are created and no MCP save is attempted if credentials are absent.

- [ ] **Step 3: Build Docker image**

Run: `docker build -f Dockerfile.secondbrain-learner -t secondbrain-learner:local .`

Expected: image builds.

## Task 6: Deploy to Server

**Files:** deployment artifact upload, remote `/opt/secondbrain/learning`.

- [ ] **Step 1: Backup remote learning directory if present**

Create timestamped backup under `/opt/secondbrain/backups/`.

- [ ] **Step 2: Upload source and deployment files**

Upload `secondbrain_learner/`, `Dockerfile.secondbrain-learner`, and `deploy/` into `/opt/secondbrain/learning/app`.

- [ ] **Step 3: Create `/opt/secondbrain/learning/secondbrain-learner.env`**

Populate from current SecondBrain `.env` without printing secrets:

- `MCP_URL=https://your-secondbrain-mcp.example/`
- `MCP_BEARER_TOKEN` from `secondbrain-mcp` env
- `OPENAI_BASE_URL`
- `OPENAI_API_KEY`
- `OPENAI_MODEL`
- learner thresholds and data directory

- [ ] **Step 4: Build remote Docker image**

Run: `docker build -f Dockerfile.secondbrain-learner -t secondbrain-learner:latest .`

- [ ] **Step 5: Install systemd service and timer**

Copy unit files to `/etc/systemd/system/`, reload daemon, enable timer.

- [ ] **Step 6: Run server dry-run**

Run: `systemctl start secondbrain-learner.service` with `LEARNER_DRY_RUN=true` first or `docker run` one-shot dry-run.

Expected: report files created, service exits 0.

- [ ] **Step 7: Run one real controlled test**

Put a synthetic session summary in `/opt/secondbrain/learning/inbox/`, run service once, confirm:

- report created;
- high-confidence safe memory saved;
- recall through public MCP can retrieve it;
- test memory can be deleted afterward.

## Task 7: Final Verification and Documentation

**Files:**
- Create: `docs/secondbrain-learner-usage.md`

- [ ] **Step 1: Document user workflow**

Include user-controlled session summary upload wording.

- [ ] **Step 2: Verify service/timer**

Run:

```bash
systemctl status secondbrain-learner.timer --no-pager
systemctl list-timers --all | grep secondbrain-learner
```

Expected: timer enabled with next run at 03:30.

- [ ] **Step 3: Verify existing services**

Run:

```bash
curl -fsS https://your-secondbrain-mcp.example/health
systemctl is-active jimmy-agents-backend.service
```

Expected: MCP health OK and jimmy active.

- [ ] **Step 4: Final local test**

Run: `python -m unittest discover -v`

Expected: all tests pass.

---

## Self-Review

- Spec coverage: covers session summary contract, learner one-shot, reports, memory blocks, sensitive filtering, review queue, deployment, timer, and frontend agent usage documentation.
- Placeholders: no TBD/TODO placeholders; implementation details are concrete and testable.
- Type consistency: all modules use Python dictionaries for candidate/report objects; MCP client exposes `save`, `recall`, and `call_tool`.
