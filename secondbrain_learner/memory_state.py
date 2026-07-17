import json
from datetime import datetime


USER_PROFILE_SCHEMA = "user_profile.v1"
PROFILE_MAX_RECENT_CHANGES = 50


class LearningState:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.state_dir = data_dir / "state"

    def apply_saved_memories(self, memories, inputs=None):
        inputs = inputs or []
        sources = _sources_from_inputs(inputs)
        updated_blocks = self._apply_memory_blocks(memories, sources)
        timeline_events = self._append_preference_timeline(memories, sources)
        return {"updated_blocks": updated_blocks, "timeline_events": timeline_events}

    def write_user_profile(self):
        """Compile a small, local-only profile from durable memory state.

        The profile deliberately contains derived memory entries and provenance,
        rather than raw summaries or conversation text. It is safe to mount
        read-only into the MCP wrapper for cross-device startup recall.
        """
        blocks_data = self._read_json("memory_blocks.json", {"blocks": {}})
        blocks = blocks_data.get("blocks", {}) if isinstance(blocks_data, dict) else {}
        profile = {
            "schema": USER_PROFILE_SCHEMA,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "user_facts": self._profile_entries(blocks.get("global:user-profile", {})),
            "preferences": self._profile_entries(blocks.get("global:user-preferences", {})),
            "agent_rules": self._profile_entries(blocks.get("global:agent-rules", {})),
            "project_context": {},
            "recent_changes": [],
        }

        for scope, block in blocks.items():
            if not isinstance(scope, str) or not scope.startswith("project:"):
                continue
            project_name = scope[len("project:"):].strip()
            if project_name:
                profile["project_context"][project_name] = self._profile_entries(block)

        timeline_data = self._read_json("preference_timeline.json", {"events": []})
        events = timeline_data.get("events", []) if isinstance(timeline_data, dict) else []
        profile["recent_changes"] = self._profile_timeline(events)[:PROFILE_MAX_RECENT_CHANGES]
        self._write_json("user_profile.json", profile)
        return profile

    def _profile_entries(self, block):
        if not isinstance(block, dict):
            return []
        entries = [entry for entry in (block.get("entries", []) or []) if _is_active(entry)]
        return _dedupe_profile_entries(entries)

    def _profile_timeline(self, events):
        active_events = [event for event in events if _is_active(event)]
        return _dedupe_profile_entries(active_events)

    def conflict_reason(self, candidate):
        content = str(candidate.get("content", ""))
        candidate_provider = _embedding_provider(content)
        if not candidate_provider:
            return ""
        for entry in self._block_entries(candidate.get("scope")):
            existing_provider = _embedding_provider(entry.get("content", ""))
            if existing_provider and existing_provider != candidate_provider:
                return "embedding provider conflict"
        return ""

    def _apply_memory_blocks(self, memories, sources):
        data = self._read_json("memory_blocks.json", {"blocks": {}})
        blocks = data.setdefault("blocks", {})
        updated = []
        observed_at = datetime.now().isoformat(timespec="seconds")
        for memory in memories:
            scope = str(memory.get("scope", "global:learning-digest"))
            content = str(memory.get("content", "")).strip()
            if not content:
                continue
            block = blocks.setdefault(scope, {"version": 0, "entries": []})
            block["version"] = int(block.get("version", 0)) + 1
            block.setdefault("entries", []).append(
                {
                    "type": str(memory.get("type", "memory")),
                    "content": content,
                    "confidence": float(memory.get("confidence", 0)),
                    "status": "active",
                    "observed_at": observed_at,
                    "sources": sources,
                }
            )
            updated.append({"scope": scope, "version": block["version"], "content": content})
        self._write_json("memory_blocks.json", data)
        return updated

    def _append_preference_timeline(self, memories, sources):
        data = self._read_json("preference_timeline.json", {"events": []})
        events = data.setdefault("events", [])
        appended = []
        observed_at = datetime.now().isoformat(timespec="seconds")
        for memory in memories:
            if not _is_preference(memory):
                continue
            event = {
                "type": str(memory.get("type", "memory")),
                "scope": str(memory.get("scope", "global:user-preferences")),
                "content": str(memory.get("content", "")).strip(),
                "confidence": float(memory.get("confidence", 0)),
                "status": "active",
                "observed_at": observed_at,
                "source_session_id": _first_source_session_id(sources),
                "sources": sources,
            }
            events.append(event)
            appended.append(event)
        self._write_json("preference_timeline.json", data)
        return appended

    def _block_entries(self, scope):
        data = self._read_json("memory_blocks.json", {"blocks": {}})
        blocks = data.get("blocks", {})
        scopes = [str(scope)] if scope else list(blocks.keys())
        entries = []
        for item_scope in scopes:
            block = blocks.get(item_scope, {})
            entries.extend(block.get("entries", []) or [])
        return entries

    def _read_json(self, filename, default):
        path = self.state_dir / filename
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except json.JSONDecodeError as exc:
            raise ValueError(f"{filename} contains invalid JSON") from exc

    def _write_json(self, filename, data):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        path = self.state_dir / filename
        temporary = path.with_name(f".{path.name}.tmp")
        try:
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _sources_from_inputs(inputs):
    sources = []
    for item in inputs:
        if not isinstance(item, dict):
            continue
        source = {"source": str(item.get("source", "unknown")), "id": str(item.get("id", "unknown"))}
        if item.get("session_id"):
            source["session_id"] = str(item["session_id"])
        if isinstance(item.get("scopes"), list):
            source["scopes"] = [str(scope) for scope in item["scopes"]]
        sources.append(source)
    return sources


def _first_source_session_id(sources):
    for source in sources:
        if source.get("session_id"):
            return source["session_id"]
    return None


def _is_preference(memory):
    return memory.get("type") == "preference" or memory.get("scope") == "global:user-preferences"


def _embedding_provider(content):
    text = str(content).lower()
    local_markers = ("bge", "sidecar", "local embedding", "local embeddings")
    cloud_markers = ("gemini embedding", "google embedding", "cloud embedding api", "embedding api")
    if any(marker in text for marker in local_markers):
        return "local"
    if any(marker in text for marker in cloud_markers):
        return "cloud"
    return ""


def _is_active(entry):
    return isinstance(entry, dict) and str(entry.get("status", "active")) == "active" and bool(str(entry.get("content", "")).strip())


def _profile_sort_key(entry):
    try:
        confidence = float(entry.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    return confidence, str(entry.get("observed_at", ""))


def _normalized_content(value):
    return " ".join(str(value).split()).casefold()


def _dedupe_profile_entries(entries):
    best = {}
    sources_by_content = {}
    for entry in entries:
        key = _normalized_content(entry.get("content", ""))
        if not key:
            continue
        sources_by_content.setdefault(key, []).extend(entry.get("sources", []) or [])
        current = best.get(key)
        if current is None or _profile_sort_key(entry) > _profile_sort_key(current):
            best[key] = dict(entry)
    for key, entry in best.items():
        sources = _dedupe_sources(sources_by_content.get(key, []))
        if sources:
            entry["sources"] = sources
    return sorted(best.values(), key=_profile_sort_key, reverse=True)


def _dedupe_sources(sources):
    unique = []
    seen = set()
    for source in sources:
        if not isinstance(source, dict):
            continue
        key = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key not in seen:
            seen.add(key)
            unique.append(source)
    return unique
