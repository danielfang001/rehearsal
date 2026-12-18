"""A stand-in for `claude -p` in streaming mode, for tests/test_llm.py."""
import json
import os
import sys

line = sys.stdin.readline()
if not line:
    sys.exit(1)  # input closed before a prompt: exit, as claude does
text = json.loads(line)["message"]["content"]
print(json.dumps({"type": "system"}))
print(json.dumps({"type": "result", "is_error": False, "duration_api_ms": 10,
                  "structured_output": {"word": f"{text}:{os.getpid()}"}}))
