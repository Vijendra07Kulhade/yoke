"""Synthetic gateway protocol fixtures used across suites."""

import json
from yoke.providers.transport import HttpResponse

ORIGIN = "https://gateway.example.invalid"


TOKEN = "synthetic-test-token"


def wire(content="hello", *, reason="stop", calls=None, **extra):
    message = {"role": "assistant", "content": content}
    if calls is not None:
        message["tool_calls"] = calls
    payload = {
        "model": "returned-model",
        "choices": [{"index": 0, "message": message, "finish_reason": reason}],
        **extra,
    }
    return HttpResponse(200, json.dumps(payload).encode())


def wire_call(arguments='{"text":"hi"}', *, identifier="call-one"):
    return {
        "id": identifier,
        "type": "function",
        "function": {"name": "count_words", "arguments": arguments},
    }
