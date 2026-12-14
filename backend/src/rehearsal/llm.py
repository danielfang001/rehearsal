"""One way to ask Claude for JSON, with three backends:

  cli   `claude -p` (default when installed). Uses your Claude Code login.
  api   the Anthropic SDK. Needs `ant auth login` or ANTHROPIC_API_KEY.
  mock  no model; callers fall back to their own offline rules.

Pick with REHEARSAL_BACKEND.
"""

import json
import logging
import os
import shutil
import subprocess
import threading
import time

from pydantic import BaseModel


def choose_backend() -> str:
    choice = os.environ.get("REHEARSAL_BACKEND") or ("mock" if os.environ.get("REHEARSAL_MOCK") == "1" else "")
    if choice in ("mock", "api", "cli"):
        return choice
    return "cli" if shutil.which("claude") else "api"


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic schema with every field required and no extra fields, as structured output wants."""
    schema = model.model_json_schema()

    def fix(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            # names and display hints (library.py's ui/label/hint) aren't allowed in strict mode. Only drop them
            # when they're strings: a field that is itself called "label" has a schema (a dict) as its value.
            for k in ("title", "ui", "label", "hint"):
                if isinstance(node.get(k), str):
                    node.pop(k)
            node.pop("default", None)
            for v in node.values():
                fix(v)
        elif isinstance(node, list):
            for v in node:
                fix(v)

    fix(schema)
    return schema


class Refused(Exception):
    pass


# Every model call is timed (docs/SPEED.md). A test or script can read TIMINGS to see where a turn's time went;
# each call also goes to the log: "model call SceneOut 9.1s (model 6.8s, start-up 2.3s), 14000 chars in".
log_ = logging.getLogger("rehearsal.llm")
TIMINGS: list[dict] = []
_timing_lock = threading.Lock()


def _timed(schema: str, chars: int, wall: float, model: float | None) -> None:
    t = {"what": schema, "seconds": round(wall, 2), "model": None if model is None else round(model, 2), "chars_in": chars}
    with _timing_lock:
        TIMINGS.append(t)
        del TIMINGS[:-500]
    extra = f" (model {model:.1f}s, start-up {wall - model:.1f}s)" if model is not None else ""
    log_.warning("model call %s %.1fs%s, %d chars in", schema, wall, extra, chars)


def ask_json[T: BaseModel](backend: str, system: str, prompt: str, schema: type[T], effort: str = "low") -> T:
    if backend == "cli":
        return _cli(system, prompt, schema, effort)
    if backend == "api":
        return _api(system, prompt, schema, effort)
    raise ValueError("mock backend has no model; use the caller's offline rules")


def _cli[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str) -> T:
    # Tools, MCP servers, skills and settings files are all off: it only writes JSON.
    cmd = [
        "claude", "-p", "--model", "opus", "--effort", effort,
        "--system-prompt", system,
        "--json-schema", json.dumps(strict_schema(schema)), "--output-format", "json",
        "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
        "--setting-sources", "", "--no-session-persistence",
    ]
    start = time.monotonic()
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=180)
    wall = time.monotonic() - start
    if proc.returncode != 0:
        raise RuntimeError(f"claude -p failed: {proc.stderr.strip() or proc.stdout[:300]}")
    out = json.loads(proc.stdout)
    api_ms = out.get("duration_api_ms")
    _timed(schema.__name__, len(system) + len(prompt), wall, api_ms / 1000 if isinstance(api_ms, (int, float)) else None)
    if out.get("is_error") or "structured_output" not in out:
        raise RuntimeError(f"claude -p returned no JSON: {str(out.get('result'))[:300]}")
    return schema.model_validate(out["structured_output"])


_client = None


def _api[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str) -> T:
    global _client
    import anthropic

    _client = _client or anthropic.Anthropic()
    resp = _client.beta.messages.create(
        model="claude-opus-5-5",
        max_tokens=4000,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": strict_schema(schema)}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise Refused(str(resp.stop_details))
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("response cut off at max_tokens")
    raw = next(b.text for b in resp.content if b.type == "text")
    return schema.model_validate(json.loads(raw))
