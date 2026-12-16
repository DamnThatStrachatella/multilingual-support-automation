"""Exercise the real HTTP adapter against a synthetic loopback fixture, not an LLM."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from support_agent.domain import RetrievedDoc
from support_agent.model_api import ModelAnswer, ModelConfig, ModelUnavailable


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        self.server.calls += 1
        self.server.path_seen = self.path
        self.server.request_seen = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.server.redirect:
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/forbidden")
            self.end_headers()
            return
        content = json.dumps(
            {"answer": "Откройте покупки и скачайте чек.", "source_ids": ["receipt"]}
        )
        data = json.dumps(
            {
                "choices": [{"finish_reason": "stop", "message": {"content": content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ModelHTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), FixtureHandler)
        self.server.calls = 0
        self.server.redirect = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.model = ModelAnswer(
            ModelConfig("http://127.0.0.1:" + str(self.server.server_port) + "/v1", "fixture-model")
        )
        self.docs = [RetrievedDoc("receipt", "Откройте покупки и скачайте чек.")]

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.server_close()

    def test_http_request_and_response(self):
        self.assertIn("чек", self.model.answer("Где чек?", self.docs, "ru"))
        self.assertEqual(self.server.path_seen, "/v1/chat/completions")
        self.assertEqual(self.server.request_seen["model"], "fixture-model")
        self.assertEqual(self.server.request_seen["max_completion_tokens"], 512)
        self.assertEqual(self.model.last_usage["total_tokens"], 18)
        self.assertEqual(self.server.calls, 1)

    def test_redirect_is_blocked_without_retry(self):
        self.server.redirect = True
        with self.assertRaises(ModelUnavailable):
            self.model.answer("Где чек?", self.docs, "ru")
        self.assertEqual(self.server.calls, 1)
        self.assertEqual(self.model.calls, 1)


if __name__ == "__main__":
    unittest.main()
