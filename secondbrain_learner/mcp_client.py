import json
import urllib.error
import urllib.request
import uuid


class McpError(RuntimeError):
    pass


class McpClient:
    def __init__(self, url, bearer_token, timeout=60):
        self.url = url.rstrip("/") + "/"
        self.bearer_token = bearer_token
        self.timeout = timeout

    def rpc(self, method, params=None):
        payload = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method}
        if params is not None:
            payload["params"] = params
        headers = {"content-type": "application/json"}
        if self.bearer_token:
            headers["authorization"] = f"Bearer {self.bearer_token}"
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise McpError(f"MCP HTTP {exc.code}") from exc
        if "error" in body:
            raise McpError(str(body["error"]))
        return body["result"]

    def call_tool(self, name, arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        text = result["content"][0]["text"]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def save(self, content, scope):
        return self.call_tool("secondbrain_save", {"content": content, "scope": scope})

    def recall(self, query, scope=None):
        args = {"query": query}
        if scope:
            args["scope"] = scope
        return self.call_tool("secondbrain_recall", args)

    def document_list(self, limit=None, page=None):
        args = {}
        if limit is not None:
            args["limit"] = limit
        if page is not None:
            args["page"] = page
        return self.call_tool("secondbrain_document_list", args)

    def document_get(self, document_id):
        return self.call_tool("secondbrain_document_get", {"documentId": document_id})
