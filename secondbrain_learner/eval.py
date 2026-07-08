import json


DEFAULT_RECALL_CASES = [
    {
        "id": "mcp_address",
        "query": "SecondBrain MCP \u5730\u5740\u662f\u4ec0\u4e48\uff1f",
        "scope": "global:learning-digest",
        "expected_any": ["mcp", "https://", "\u5730\u5740"],
    },
    {
        "id": "auto_upload",
        "query": "Conversations are not uploaded automatically user-approved distilled summaries explicitly asks",
        "scope": "global:agent-rules",
        "expected_any": [
            "not uploaded automatically",
            "user approval",
            "user-approved",
            "explicitly asks",
        ],
    },
    {
        "id": "deployment",
        "query": "SecondBrain \u90e8\u7f72\u5728\u54ea\u91cc\uff1f",
        "scope": "project:secondbrain",
        "expected_any": ["/opt/secondbrain", "container", "deployed", "\u5bb9\u5668", "\u90e8\u7f72"],
    },
    {
        "id": "user_preferences",
        "query": "User prefers containerized private deployments local BGE embedding sidecars proactive engineering audits verified server-state claims Chinese manuals no secret exposure",
        "scope": "global:user-preferences",
        "expected_any": ["prefers", "preference", "containerized", "BGE", "proactive"],
    },
]


def evaluate_recall(mcp, cases=None):
    cases = cases or DEFAULT_RECALL_CASES
    results = []
    for case in cases:
        results.append(_evaluate_case(mcp, case))
    return {
        "total": len(results),
        "passed": sum(1 for item in results if item["passed"]),
        "cases": results,
    }


def report_to_json(report):
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)


def _evaluate_case(mcp, case):
    try:
        result = mcp.recall(case["query"], scope=case.get("scope"))
        text = "\n".join(_texts_from_result(result))
        passed = _matches_expected(text, case.get("expected_any", []))
        return {
            "id": case["id"],
            "query": case["query"],
            "scope": case.get("scope"),
            "passed": passed,
            "matched_text_chars": len(text),
            "expected_any": case.get("expected_any", []),
        }
    except Exception as exc:
        return {
            "id": case["id"],
            "query": case["query"],
            "scope": case.get("scope"),
            "passed": False,
            "error": str(exc),
            "expected_any": case.get("expected_any", []),
        }


def _matches_expected(text, expected_any):
    normalized = text.lower()
    return any(str(keyword).lower() in normalized for keyword in expected_any)


def _texts_from_result(result):
    if not isinstance(result, dict):
        return [str(result)] if result else []
    texts = []
    for item in result.get("results", []) or []:
        if not isinstance(item, dict):
            continue
        for key in ("content", "summary", "title"):
            if item.get(key):
                texts.append(str(item[key]))
        for chunk in item.get("chunks", []) or []:
            if isinstance(chunk, dict) and chunk.get("content"):
                texts.append(str(chunk["content"]))
    return texts
