"""End-to-end: question -> document search -> OpenAI-compatible local server -> answer.

A stand-in server on 127.0.0.1 plays the part of llama-server, Ollama, or LM Studio,
so this test needs no network and no model download.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from conftest import make_pdf

from instructional_assistant import answers
from instructional_assistant.config import KeyStore, Settings
from instructional_assistant.library import DocumentLibrary
from instructional_assistant.providers import make_chat_client

RECEIVED = {}


class FakeServer(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        RECEIVED.update(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ["Wait 5 minutes ", "for the DC link to discharge [1]."]:
            chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                     "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def test_local_server_answer_with_citation(tmp_path, isolated_profile):
    server = HTTPServer(("127.0.0.1", 0), FakeServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        docs = tmp_path / "docs"
        docs.mkdir()
        make_pdf(docs / "Drive Manual.pdf", ["Intro", "Wait 5 minutes for the DC link to discharge."])
        lib = DocumentLibrary(docs, tmp_path / "data", embedder=None)
        lib.refresh()

        s = Settings()
        s.provider, s.base_url, s.model = "local", f"http://127.0.0.1:{server.server_port}/v1", "qwen-test"
        question = "How long for the DC link to discharge?"
        passages = lib.search(question)
        system, messages = answers.build_request("Profile.", question, passages, True)
        reply = "".join(make_chat_client(s, KeyStore()).stream(system, messages))

        assert reply == "Wait 5 minutes for the DC link to discharge [1]."
        assert RECEIVED["model"] == "qwen-test"
        assert "Drive Manual.pdf, page 2" in RECEIVED["messages"][1]["content"]
    finally:
        server.shutdown()
