"""Ask Claude for JSON through `claude -p` (cli), the Anthropic SDK (api) or no model (mock): REHEARSAL_BACKEND."""

import atexit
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


# every model call is timed: docs/SPEED.md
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


def ask_json[T: BaseModel](backend: str, system: str, prompt: str, schema: type[T], effort: str = "low",
                           model: str = "opus") -> T:
    if backend == "cli":
        return _cli(system, prompt, schema, effort, model)
    if backend == "api":
        return _api(system, prompt, schema, effort, model)
    raise ValueError("mock backend has no model; use the caller's offline rules")


# claude -p started ahead of time: docs/SPEED.md

CLAUDE = "claude"  # tests swap in a stand-in
WARM_MINUTES = 10
WARM_MAX = 6
PER_KEY = 4
MEM_RESERVE_MB = 300
_warm: dict[tuple, list[tuple[float, subprocess.Popen]]] = {}
_warm_lock = threading.Lock()
_busy: dict[tuple, int] = {}
_want: dict[tuple, int] = {}
_setups: dict[tuple, tuple] = {}


def register(system: str, schema: type[BaseModel], effort: str = "low", model: str = "opus") -> None:
    _setups[(system, schema.__name__, effort, model)] = (system, schema, effort, model)


def _free_mb() -> float | None:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def _begin(key: tuple) -> None:
    with _warm_lock:
        _busy[key] = _busy.get(key, 0) + 1
        _want[key] = min(PER_KEY, max(_want.get(key, 1), _busy[key]))


def _end(key: tuple) -> None:
    with _warm_lock:
        _busy[key] = max(0, _busy.get(key, 0) - 1)


def _start(cmd: list[str]) -> subprocess.Popen:
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _close(p: subprocess.Popen) -> None:
    try:
        if p.stdin and not p.stdin.closed:
            p.stdin.close()
        p.wait(2)
    except (subprocess.TimeoutExpired, OSError):
        p.kill()
        p.wait()


def _take(key: tuple) -> subprocess.Popen | None:
    with _warm_lock:
        procs = _warm.get(key, [])
        while procs:
            started, p = procs.pop(0)
            if p.poll() is None and time.monotonic() - started < WARM_MINUTES * 60:
                return p
            threading.Thread(target=_close, args=(p,), daemon=True).start()
    return None


def _prestart(key: tuple, cmd: list[str]) -> None:
    for _ in range(PER_KEY):
        if not _prestart_one(key, cmd):
            return


def _prestart_one(key: tuple, cmd: list[str]) -> bool:
    # counted and started under one lock, so calls ending together don't each start the same missing one
    with _warm_lock:
        if len(_warm.get(key, [])) >= _want.get(key, 1):
            return False
        if _warm.get(key):  # a waiting claude takes about 136 MB: a second one only with memory to spare
            free = _free_mb()
            if free is not None and free < MEM_RESERVE_MB + 136:
                return False
        waiting = sorted((started, k) for k, procs in _warm.items() for started, _ in procs)
        old = []
        while len(waiting) >= WARM_MAX:
            _, k = waiting.pop(0)
            old.append(_warm[k].pop(0)[1])
            if not _warm[k]:
                del _warm[k]
        try:
            p = _start(cmd)
        except OSError:
            return False
        _warm.setdefault(key, []).append((time.monotonic(), p))
    for x in old:
        _close(x)
    t = threading.Timer(WARM_MINUTES * 60, _expire, args=(key, p))
    t.daemon = True
    t.start()
    return True


def _expire(key: tuple, p: subprocess.Popen) -> None:
    with _warm_lock:
        procs = _warm.get(key, [])
        mine = [x for x in procs if x[1] is p]
        for x in mine:
            procs.remove(x)
        if mine:
            _want[key] = max(1, _want.get(key, 1) - 1)
    if mine:
        _close(p)


def close_all() -> None:
    with _warm_lock:
        procs = [p for ps in _warm.values() for _, p in ps]
        _warm.clear()
    for p in procs:
        _close(p)


atexit.register(close_all)


def _command(system: str, schema: type[BaseModel], effort: str, model: str = "opus") -> list[str]:
    # Tools, MCP servers, skills and settings files are all off: it only writes JSON.
    return [
        CLAUDE, "-p", "--model", model, "--effort", effort,
        "--system-prompt", system,
        "--json-schema", json.dumps(strict_schema(schema)),
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
        "--setting-sources", "", "--no-session-persistence",
    ]


def warm_up(calls: list[tuple] | None = None) -> None:
    for system, schema, effort, *model in calls or []:
        register(system, schema, effort, *model)
    for system, schema, effort, model in list(_setups.values()):
        cmd = _command(system, schema, effort, model)
        _prestart(tuple(cmd), cmd)


def ask_checked[T: BaseModel](backend: str, system: str, prompt: str, schema: type[T], check, effort: str = "low",
                              tries: int = 3, model: str = "opus") -> tuple[T, list[str]]:
    if backend == "cli":
        return _cli_checked(system, prompt, schema, effort, check, tries, model)
    if backend == "api":
        return _api_checked(system, prompt, schema, effort, check, tries, model)
    raise ValueError("mock backend has no model; use the caller's offline rules")


def converse(send, prompt: str, check, tries: int, name: str = "") -> tuple:
    answer = send(prompt)
    problems = check(answer)
    for _ in range(tries - 1):
        if not problems:
            break
        log_.warning("%s sent back: %s", name, "; ".join(problems))
        answer = send(again(problems))
        problems = check(answer)
    return answer, problems


def again(problems: list[str]) -> str:
    return ("Your answer can't be used as it is:\n" + "\n".join(f"- {x}" for x in problems)
            + "\nAnswer again in full, fixed.")


def _cli_checked[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str, check, tries: int,
                               model: str = "opus") -> tuple[T, list[str]]:
    cmd = _command(system, schema, effort, model)
    key = tuple(cmd)
    start = time.monotonic()
    _begin(key)
    try:
        return _cli_checked_run(cmd, key, start, system, prompt, schema, check, tries)
    finally:
        _end(key)


def _cli_checked_run[T: BaseModel](cmd: list[str], key: tuple, start: float, system: str, prompt: str, schema: type[T],
                                   check, tries: int) -> tuple[T, list[str]]:
    proc = _take(key) or _start(cmd)
    _prestart(key, cmd)
    timer = threading.Timer(180 * tries, proc.kill)
    timer.daemon = True
    timer.start()

    def send(text: str) -> T:
        proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            if not line.startswith("{"):
                continue
            out = json.loads(line)
            if out.get("type") != "result":
                continue
            if out.get("is_error") or "structured_output" not in out:
                raise RuntimeError(f"claude -p returned no JSON: {str(out.get('result'))[:300]}")
            return schema.model_validate(out["structured_output"])
        raise RuntimeError(f"claude -p failed: {(proc.stderr.read() if proc.stderr else '').strip()[:300]}")

    try:
        answer, problems = converse(send, prompt, check, tries, schema.__name__)
    finally:
        timer.cancel()
        _close(proc)
    _timed(schema.__name__, len(system) + len(prompt), time.monotonic() - start, None)
    return answer, problems


def _cli[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str, model: str = "opus") -> T:
    cmd = _command(system, schema, effort, model)
    key = tuple(cmd)
    start = time.monotonic()
    _begin(key)
    try:
        return _cli_run(cmd, key, start, system, prompt, schema)
    finally:
        _end(key)


def _cli_run[T: BaseModel](cmd: list[str], key: tuple, start: float, system: str, prompt: str, schema: type[T]) -> T:
    proc = _take(key) or _start(cmd)
    _prestart(key, cmd)  # the next call with this key won't wait for start-up
    message = {"type": "user", "message": {"role": "user", "content": prompt}}
    try:
        stdout, stderr = proc.communicate(json.dumps(message) + "\n", timeout=180)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise RuntimeError("claude -p took over 3 minutes")
    wall = time.monotonic() - start
    out = next((x for x in (json.loads(l) for l in stdout.splitlines() if l.startswith("{")) if x.get("type") == "result"), None)
    if proc.returncode != 0 or out is None:
        raise RuntimeError(f"claude -p failed: {stderr.strip()[:300] or stdout[-300:]}")
    api_ms = out.get("duration_api_ms")
    _timed(schema.__name__, len(system) + len(prompt), wall, api_ms / 1000 if isinstance(api_ms, (int, float)) else None)
    if out.get("is_error") or "structured_output" not in out:
        raise RuntimeError(f"claude -p returned no JSON: {str(out.get('result'))[:300]}")
    return schema.model_validate(out["structured_output"])


_client = None
API_MODELS = {"opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}


def _api[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str, model: str = "opus") -> T:
    global _client
    import anthropic

    _client = _client or anthropic.Anthropic()
    resp = _client.beta.messages.create(
        model=API_MODELS[model],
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


def _api_checked[T: BaseModel](system: str, prompt: str, schema: type[T], effort: str, check, tries: int,
                               model: str = "opus") -> tuple[T, list[str]]:
    global _client
    import anthropic

    _client = _client or anthropic.Anthropic()
    messages: list[dict] = []

    def send(text: str) -> T:
        messages.append({"role": "user", "content": text})
        resp = _client.beta.messages.create(
            model=API_MODELS[model],
            max_tokens=4000,
            system=system,
            messages=messages,
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": strict_schema(schema)}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise Refused(str(resp.stop_details))
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("response cut off at max_tokens")
        messages.append({"role": "assistant", "content": resp.content})
        return schema.model_validate(json.loads(next(b.text for b in resp.content if b.type == "text")))

    return converse(send, prompt, check, tries, schema.__name__)
