"""Loopback-only demonstration UI. Not a production web service."""

import argparse
import hmac
import json
import secrets
import tempfile
import time
import uuid
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .cache import AnswerCache
from .demo_admin import Operation, Request
from .model_api import ModelAnswer, ModelConfig
from .observability import ListObserver
from .workflow import Sandbox

ASSETS = Path(__file__).with_name("web")


class Controller:
    def __init__(self, path, answerer=None):
        self.path = path
        self.answerer = answerer
        self.cache = AnswerCache()

    def status(self, bot):
        model = self.answerer
        return {
            "mode": "llm" if model else "offline",
            "model": model.config.model if model else None,
            "model_calls": model.calls if model else 0,
            "model_call_limit": model.config.max_calls if model else 0,
            "tickets": bot.db.execute("SELECT count(*) FROM tickets").fetchone()[0],
            "simulated_effects": bot.db.execute("SELECT count(*) FROM effects").fetchone()[0],
            "synthetic_only": True,
        }

    def handle(self, route, payload):
        obs = ListObserver()
        bot = Sandbox(self.path, observer=obs, answerer=self.answerer, cache=self.cache)
        started = time.perf_counter()
        try:
            if route == "/api/message":
                event = {
                    "conversationId": payload.get("conversation_id"),
                    "eventId": payload.get("event_id") or uuid.uuid4().hex,
                    "message": payload.get("message"),
                    "language": payload.get("language") or None,
                }
                if self.answerer:
                    self.answerer.last_error, self.answerer.last_usage = None, {}
                result = bot.webhook(event)
                candidates = next(
                    (e["candidates"] for e in obs.events if e["event"] == "retrieval"), []
                )
                cards = []
                for candidate in candidates:
                    row = bot.agent.retrieval.rows.get(candidate["id"])
                    if row:
                        lang = candidate.get("language") or "ru"
                        cards.append(
                            {
                                **candidate,
                                "text": row[1].get(lang, row[1]["en"]),
                                "cited": candidate["id"] in result["sources"],
                            }
                        )
                if not cards:  # Replays do not run retrieval again.
                    for source in result["sources"]:
                        row = bot.agent.retrieval.rows.get(source)
                        if row:
                            cards.append(
                                {
                                    "id": source,
                                    "text": row[1].get(event["language"], row[1]["ru"]),
                                    "cited": True,
                                    "score": None,
                                }
                            )
                response = {
                    "result": result,
                    "events": obs.events,
                    "sources": cards,
                    "model_error": self.answerer.last_error if self.answerer else None,
                    "usage": self.answerer.last_usage if self.answerer else {},
                }
            elif route == "/api/prepare":
                ticket = self.ticket(payload)
                operation = Operation(payload.get("operation"))
                found = bot.db.execute(
                    "SELECT status FROM tickets WHERE id=?", (ticket,)
                ).fetchone()
                if not found:
                    raise ValueError("unknown ticket")
                if found[0] == "queued":
                    bot.assign(ticket)
                existing = bot.db.execute(
                    "SELECT operation,status FROM tasks WHERE id=?", (ticket,)
                ).fetchone()
                if existing:
                    if existing[0] != operation.value:
                        raise ValueError("ticket already has another operation")
                    status = existing[1]
                else:
                    request = Request(operation, "fictional-order-" + ticket, "fictional-customer")
                    # Server-owned fixture. A client cannot supply an approval or risk result.
                    status = bot.register(ticket, request, True)
                response = {
                    "operation": operation.value,
                    "operation_status": status,
                    "fixture": True,
                }
            elif route == "/api/confirm":
                ticket = self.ticket(payload)
                row = bot.db.execute(
                    "SELECT customer,reference FROM tasks WHERE id=? AND operation='refund'",
                    (ticket,),
                ).fetchone()
                if not row:
                    raise ValueError("no prepared refund")
                request = Request(Operation.REFUND, row[1], row[0])
                response = {
                    "operation_status": bot.confirm_refund(ticket, request),
                    "fixture": True,
                }
            elif route == "/api/status":
                response = {}
            else:
                raise ValueError("unknown route")
            return {
                **response,
                "status": self.status(bot),
                "elapsed_ms": round(1000 * (time.perf_counter() - started), 1),
            }
        finally:
            bot.close()

    @staticmethod
    def ticket(payload):
        ticket = payload.get("ticket_id")
        if not isinstance(ticket, str) or not ticket or len(ticket) > 2000:
            raise ValueError("invalid ticket")
        return ticket


class DashboardServer(HTTPServer):
    def __init__(self, port=8765, controller=None):
        self.temp = tempfile.TemporaryDirectory(prefix="support-demo-")
        self.token = secrets.token_urlsafe(32)
        self.controller = controller or Controller(Path(self.temp.name) / "demo.sqlite3")
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def origin(self):
        return "http://127.0.0.1:" + str(self.server_port)

    def server_close(self):
        super().server_close()
        self.temp.cleanup()


class Handler(BaseHTTPRequestHandler):
    server_version = "SupportDemo"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, fmt, *args):
        pass  # No dialogue text, tokens or request bodies in access logs.

    def valid_host(self):
        return self.headers.get("Host") == "127.0.0.1:" + str(self.server.server_port)

    def send(self, code, body, kind="application/json; charset=utf-8"):
        data = (
            body
            if isinstance(body, bytes)
            else json.dumps(body, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.valid_host():
            return self.send(403, {"error": "host_rejected"})
        files = {
            "/": ("index.html", "text/html"),
            "/app.js": ("app.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
        }
        if self.path not in files:
            return self.send(404, {"error": "not_found"})
        name, kind = files[self.path]
        text = (ASSETS / name).read_text(encoding="utf-8")
        if name == "index.html":
            text = text.replace("__DEMO_TOKEN__", self.server.token)
        self.send(200, text.encode("utf-8"), kind + "; charset=utf-8")

    def reject(self, code, error):
        # Drain only a bounded declared body before closing. Closing with unread
        # POST bytes can reset the socket before clients receive the rejection.
        # Never parse the body or invoke the controller on a rejected request.
        self.close_connection = True
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if 0 < length <= 65536:
                self.rfile.read(length)
        except (ValueError, OSError):
            pass
        return self.send(code, {"error": error})

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin") != self.server.origin:
            return self.reject(403, "origin_rejected")
        supplied = self.headers.get("X-Demo-Token", "").encode("utf-8")
        if not hmac.compare_digest(supplied, self.server.token.encode("ascii")):
            return self.reject(403, "token_rejected")
        if self.headers.get("Content-Type") != "application/json" or self.headers.get(
            "Transfer-Encoding"
        ):
            return self.reject(415, "json_required")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                return self.reject(413, "body_size_rejected")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("object required")
            self.send(200, self.server.controller.handle(self.path, payload))
        except (ValueError, KeyError, TypeError):
            self.send(400, {"error": "invalid_request"})
        except Exception:
            self.send(500, {"error": "demo_processing_failed"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--offline", action="store_true", help="Ignore model environment settings; no LLM calls"
    )
    args = parser.parse_args()
    config = None if args.offline else ModelConfig.from_env()
    answerer = ModelAnswer(config) if config else None
    with DashboardServer(args.port) as server:
        server.controller.answerer = answerer
        print("Support demo:", server.origin, flush=True)
        print(
            "Mode:", "LLM (bounded, opt-in)" if answerer else "offline (no model calls)", flush=True
        )
        with suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    main()
