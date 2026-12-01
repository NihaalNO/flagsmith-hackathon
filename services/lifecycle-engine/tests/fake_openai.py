"""Fakes for OpenAI-compatible chat-completions servers (no external network)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}


def completion(content, finish="stop", refusal=None) -> str:
    msg = {"role": "assistant", "content": content}
    if refusal:
        msg["refusal"] = refusal
    return json.dumps({"id": "c1", "object": "chat.completion", "choices": [{"index": 0, "message": msg, "finish_reason": finish}]})


def fake_post(status=200, text=None, calls=None, exc=None):
    """An injectable `post` for OpenAICompatibleProvider: records calls, returns or raises."""
    def post(url, headers, body, timeout):
        if calls is not None:
            calls.append({"url": url, "headers": headers, "body": body, "timeout": timeout})
        if exc:
            raise exc
        return status, text if text is not None else completion('{"a": 1}')
    return post


class FakeOpenAIServer:
    """A local HTTP server answering /chat/completions with `reply` (JSON) as the message
    content. Each instance has its own state; requests are recorded in `received`."""

    def __init__(self):
        self.received: list[dict] = []
        self.reply: dict = {}
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                server.received.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                payload = completion(json.dumps(server.reply)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self._http = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}/v1"
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()
