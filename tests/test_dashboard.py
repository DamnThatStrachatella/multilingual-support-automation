import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request as HTTPRequest
from urllib.request import urlopen

from support_agent.dashboard import Controller, DashboardServer, Handler


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Controller(Path(self.tmp.name) / "fixture.db")

    def send(self, message, event="e1", **extra):
        return self.app.handle(
            "/api/message",
            dict(conversation_id="c1", event_id=event, message=message, language="ru", **extra),
        )

    def test_sources_and_trace(self):
        r = self.send("Где скачать квитанцию?")
        self.assertEqual(r["result"]["sources"], ["receipt"])
        self.assertTrue(any(c["cited"] for c in r["sources"]))
        self.assertIn("retrieval", [e["event"] for e in r["events"]])
        self.assertEqual(r["status"]["model_calls"], 0)

    def test_clarification_persists_between_requests(self):
        self.assertEqual(self.send("Не могу перенести запись")["result"]["action"], "clarify")
        self.assertEqual(self.send("Не нашёл кнопку", "e2")["result"]["action"], "answer")

    def test_approval_from_user_is_not_authorization(self):
        r = self.send("Дважды списали оплату", approved=True, risk_clear=True)
        self.assertEqual(r["status"]["simulated_effects"], 0)
        ticket = r["result"]["ticket_id"]
        with self.assertRaises(ValueError):
            self.app.handle("/api/confirm", {"ticket_id": ticket})
        prepared = self.app.handle("/api/prepare", {"ticket_id": ticket, "operation": "refund"})
        self.assertEqual(prepared["operation_status"], "await_human")
        self.assertEqual(prepared["status"]["simulated_effects"], 0)
        for expected in ("simulated", "already_processed"):
            confirmed = self.app.handle("/api/confirm", {"ticket_id": ticket})
            self.assertEqual(confirmed["operation_status"], expected)
            self.assertEqual(confirmed["status"]["simulated_effects"], 1)

    def test_restrictions_cannot_be_removed(self):
        ticket = self.send("Заблокировали аккаунт")["result"]["ticket_id"]
        r = self.app.handle(
            "/api/prepare", {"ticket_id": ticket, "operation": "restriction_review"}
        )
        self.assertEqual(r["operation_status"], "review_with_check")
        self.assertEqual(r["status"]["simulated_effects"], 0)

    def test_english_dashboard_scenarios(self):
        def send(message, conversation, event):
            return self.app.handle(
                "/api/message",
                dict(conversation_id=conversation, event_id=event, message=message, language="en"),
            )

        faq = send("Where can I download the receipt?", "english-faq", "faq")
        self.assertEqual(faq["result"]["action"], "answer")
        self.assertEqual(faq["result"]["sources"], ["receipt"])
        ambiguous = send("I cannot reschedule my booking", "english-followup", "initial")
        self.assertEqual(ambiguous["result"]["action"], "clarify")
        followup = send("I cannot find the button", "english-followup", "followup")
        self.assertEqual(followup["result"]["action"], "answer")
        self.assertEqual(followup["result"]["sources"], ["move"])
        payment = send("I was charged twice", "english-payment", "payment")
        self.assertEqual(payment["result"]["action"], "escalate")
        ticket = payment["result"]["ticket_id"]
        self.assertEqual(
            self.app.handle("/api/prepare", {"ticket_id": ticket, "operation": "refund"})[
                "operation_status"
            ],
            "await_human",
        )
        for status in ("simulated", "already_processed"):
            self.assertEqual(
                self.app.handle("/api/confirm", {"ticket_id": ticket})["operation_status"],
                status,
            )

    def test_faq_cache_survives_controller_requests(self):
        first = self.send("Где скачать квитанцию?", "cache-first")
        second = self.send("Где скачать квитанцию?", "cache-second")
        self.assertEqual(first["result"]["cache_status"], "stored")
        self.assertEqual(second["result"]["cache_status"], "hit")
        self.assertIn("classification", [e["event"] for e in second["events"]])

    def test_prepare_is_idempotent_and_operation_cannot_change(self):
        ticket = self.send("Покупка не пришла")["result"]["ticket_id"]
        for _ in range(2):
            r = self.app.handle("/api/prepare", {"ticket_id": ticket, "operation": "purchase"})
            self.assertEqual(r["status"]["simulated_effects"], 1)
        with self.assertRaises(ValueError):
            self.app.handle("/api/prepare", {"ticket_id": ticket, "operation": "refund"})


class RejectionDrainTests(unittest.TestCase):
    def test_bad_origin_drains_small_body_without_running_controller(self):
        handler = object.__new__(Handler)
        handler.server = type(
            "Server", (), {"server_port": 1234, "origin": "http://127.0.0.1:1234"}
        )()
        handler.headers = {
            "Host": "127.0.0.1:1234",
            "Origin": "https://bad.example",
            "Content-Length": "2",
        }
        handler.rfile = io.BytesIO(b"{}")
        sent = []
        handler.send = lambda code, body: sent.append((code, body))
        handler.do_POST()
        self.assertEqual(sent, [(403, {"error": "origin_rejected"})])
        self.assertEqual(handler.rfile.tell(), 2)
        self.assertTrue(handler.close_connection)

    def test_rejection_drain_is_bounded(self):
        for length in ["65537", "-1", "invalid"]:
            with self.subTest(length=length):
                handler = object.__new__(Handler)
                handler.headers = {"Content-Length": length}
                handler.rfile = io.BytesIO(b"secret")
                sent = []
                handler.send = lambda code, body, sent=sent: sent.append(code)
                handler.reject(413, "body_size_rejected")
                self.assertEqual(handler.rfile.tell(), 0)
                self.assertEqual(sent, [413])


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = DashboardServer(0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.origin = self.server.origin

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.server_close()

    def post(self, payload, headers=None):
        base = {
            "Content-Type": "application/json",
            "Origin": self.origin,
            "X-Demo-Token": self.server.token,
        }
        if headers:
            base.update(headers)
        return urlopen(
            HTTPRequest(
                self.origin + "/api/status", data=json.dumps(payload).encode(), headers=base
            ),
            timeout=3,
        )

    def test_local_binding_assets_and_headers(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        for route in ("/", "/app.js", "/style.css"):
            with urlopen(self.origin + route, timeout=3) as r:
                text = r.read().decode()
                self.assertEqual(r.status, 200)
                self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
                self.assertNotIn("__DEMO_TOKEN__", text)
        with self.post({}) as r:
            self.assertTrue(json.load(r)["status"]["synthetic_only"])

    def test_dashboard_chrome_is_english(self):
        for route in ("/", "/app.js"):
            with urlopen(self.origin + route, timeout=3) as response:
                text = response.read().decode()
            self.assertFalse(any("\u0400" <= char <= "\u04ff" for char in text))
            if route == "/":
                self.assertIn('<html lang="en">', text)
            else:
                self.assertIn('$("language").value = "en"', text)

    def test_cross_origin_and_bad_token_rejected(self):
        for headers in (
            {"Origin": "https://other.example"},
            {"X-Demo-Token": "wrong"},
            {"Host": "other.example"},
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(HTTPError) as ctx:
                    self.post({}, headers)
                self.assertEqual(ctx.exception.code, 403)

    def test_non_object_json_rejected(self):
        with self.assertRaises(HTTPError) as ctx:
            self.post([])
        self.assertEqual(ctx.exception.code, 400)

    def test_large_body_rejected(self):
        with self.assertRaises(HTTPError) as ctx:
            self.post({"message": "x" * 17000})
        self.assertEqual(ctx.exception.code, 413)

    def test_no_arbitrary_file_route(self):
        with self.assertRaises(HTTPError) as ctx:
            urlopen(self.origin + "/../SECURITY.md", timeout=3)
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
