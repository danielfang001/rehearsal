"""The builder's tools, served to `claude -p` over MCP (JSON-RPC on stdin/stdout, one message per line).

`claude -p` starts this as a separate process. It holds no state: every tool call is passed on to the
backend (POST /api/build/tool), which runs it on the draft you're looking at, so the map updates live.
ask_user waits until you answer in the builder screen.

Run by agent.py; not meant to be started by hand.
"""

import json
import os
import sys
import urllib.parse
import urllib.request

from rehearsal.draft import tool_list

BACKEND = os.environ.get("REHEARSAL_URL", "http://127.0.0.1:8000")
PROTOCOL = "2025-06-18"

ASK_USER = {
    "name": "ask_user",
    "description": "Ask the person something only they know (who's there, how someone usually reacts, what the "
                   "place looks like). Waits for their answer; they may skip, then make a sensible guess and say so.",
    "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
}


SEE_MAP = {
    "name": "see_map",
    "description": "See a picture of the map as it is now (grass green, walls dark, floors in their colours, "
                   "furniture as blocks, people as dots, you with a white ring). Use it to check a layout by eye "
                   "after big changes; `look` has the exact tiles.",
    "inputSchema": {"type": "object", "properties": {}},
}


SEE_OBJECT = {
    "name": "see_object",
    "description": "See a picture of one kind of object as the game draws it, once per state, on its tiles "
                   "(T = 48 pixels per tile). Use it after make_object to check the look.",
    "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
}


# the game server is on this machine: never through a system proxy (a VPN app), which answers local calls with 503
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def see_map(name: str = "") -> dict:
    try:
        url = BACKEND + ("/api/build/object_picture?name=" + urllib.parse.quote(name) if name else "/api/build/picture")
        with LOCAL.open(url, timeout=30) as r:
            data = json.loads(r.read())["png"]
        return {"content": [{"type": "image", "data": data, "mimeType": "image/png"}], "isError": False}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"no picture: {e}"}], "isError": True}


def post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(BACKEND + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    with LOCAL.open(req, timeout=timeout) as r:
        return json.loads(r.read())


def call(name: str, args: dict) -> tuple[str, bool]:
    try:
        if name == "ask_user":
            out = post("/api/build/ask", {"question": args.get("question", "")}, timeout=3600)
            return out.get("answer") or "(they skipped this one: make a sensible guess and mention it at the end)", True
        out = post("/api/build/tool", {"name": name, "args": args, "who": "agent"}, timeout=600)  # some plan with the model
        return out["text"], out["ok"]
    except Exception as e:  # the backend restarted or isn't there
        return f"the tool didn't run: {e}", False


def reply(msg_id, result=None, error=None) -> None:
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        out["error"] = {"code": -32601, "message": error}
    else:
        out["result"] = result
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()


def main() -> None:
    tools = tool_list() + [ASK_USER, SEE_MAP, SEE_OBJECT]
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        method, msg_id = msg.get("method"), msg.get("id")
        if msg_id is None:  # a notification ("initialized"): nothing to answer
            continue
        if method == "initialize":
            reply(msg_id, {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL),
                           "capabilities": {"tools": {}}, "serverInfo": {"name": "rehearsal", "version": "1"}})
        elif method == "tools/list":
            reply(msg_id, {"tools": tools})
        elif method == "tools/call":
            p = msg.get("params", {})
            if p.get("name") in ("see_map", "see_object"):
                reply(msg_id, see_map((p.get("arguments") or {}).get("name", "") if p["name"] == "see_object" else ""))
                continue
            text, ok = call(p.get("name", ""), p.get("arguments") or {})
            reply(msg_id, {"content": [{"type": "text", "text": text}], "isError": not ok})
        elif method == "ping":
            reply(msg_id, {})
        else:
            reply(msg_id, error=f"unknown method {method}")


if __name__ == "__main__":
    main()
