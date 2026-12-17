"""One `claude -p` call that returns JSON. Settings, skills and MCP servers are off, so it has only the tools named here."""

import json
import subprocess

from pydantic import BaseModel

from rehearsal.llm import strict_schema


def ask[T: BaseModel](system: str, prompt: str, schema: type[T], *, tools: list[str] | None = None,
                      dirs: list[str] | None = None, effort: str = "medium", timeout: int = 900) -> T:
    tools = tools or []
    cmd = ["claude", "-p", "--model", "opus", "--effort", effort, "--system-prompt", system,
           "--json-schema", json.dumps(strict_schema(schema)), "--output-format", "json",
           "--tools", ",".join(tools), "--strict-mcp-config", "--disable-slash-commands",
           "--setting-sources", "", "--no-session-persistence"]
    if tools:
        cmd += ["--allowedTools", ",".join(tools)]
    for d in dirs or []:
        cmd += ["--add-dir", d]
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"claude -p failed: {proc.stderr.strip()[:500] or proc.stdout[:500]}")
    out = json.loads(proc.stdout)
    if out.get("is_error") or "structured_output" not in out:
        raise RuntimeError(f"claude -p returned no JSON: {str(out.get('result'))[:500]}")
    return schema.model_validate(out["structured_output"])
