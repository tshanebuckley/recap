"""A stand-in for llama.cpp's llama-server in tests: the same command line, /health, and an
OpenAI-style /v1/chat/completions that asks for one recap tool, then answers with what it got.
It records its command line in $FAKE_LLAMA_ARGS."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

args = sys.argv[1:]
if "--version" in args:
    print("version: 0 (fake llama-server)", file=sys.stderr)
    sys.exit(0)
port = int(args[args.index("--port") + 1])
key = args[args.index("--api-key") + 1]
if os.environ.get("FAKE_LLAMA_ARGS"):
    with open(os.environ["FAKE_LLAMA_ARGS"], "w", encoding="utf-8") as f:
        json.dump(args, f)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"status": "ok"}) if self.path == "/health" else self._send(404, {})

    def do_POST(self):
        if self.headers.get("Authorization") != f"Bearer {key}":
            return self._send(401, {"error": {"message": "Invalid API Key"}})
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        tools = [t["function"]["name"] for t in req.get("tools", [])]
        last = req["messages"][-1]
        if last["role"] == "tool":
            msg = {
                "role": "assistant",
                "content": "The workspace has " + str(json.loads(last["content"])["images"]) + " images.",
            }
        elif "workspace_overview" in tools:
            call = {"id": "call_1", "type": "function", "function": {"name": "workspace_overview", "arguments": "{}"}}
            msg = {"role": "assistant", "content": None, "tool_calls": [call]}
        else:
            msg = {"role": "assistant", "content": "no tools"}
        self._send(
            200,
            {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": req["model"],
                "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
