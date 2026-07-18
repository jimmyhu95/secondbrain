import json
import urllib.request


class LlmClient:
    def __init__(self, base_url, api_key, model, timeout=120):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def distill(self, summaries):
        if not self.base_url or not self.api_key:
            return []
        prompt = {
            "instruction": (
                "Extract safe long-term memory candidates from user-approved session summaries, "
                "including normalized Markdown in source_markdown. Return JSON array only."
            ),
            "schema": {
                "type": "preference|fact|decision|rule|project_state",
                "scope": "global:user-preferences|global:agent-rules|global:learning-digest|project:<name>|topic:<name>|client:<name>",
                "content": "short reusable memory",
                "confidence": 0.0,
            },
            "summaries": summaries,
        }
        request_body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a careful private memory distiller. Never include secrets."},
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            "temperature": 0.1,
        }
        request = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "content-type": "application/json",
                "authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        return json.loads(_extract_json_array(content))


def _extract_json_array(value):
    text = value.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end < start:
        raise ValueError("LLM response did not contain a JSON array")
    return text[start : end + 1]
