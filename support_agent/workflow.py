"""Local demonstration. Only synthetic tickets. No real admin API or payments."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager

from .agent import SupportAgent
from .cache import AnswerCache
from .demo_admin import Operation
from .domain import Action, Inquiry
from .memory import ConversationState
from .multilingual import Combined, LocalAnswer


class Journal:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS dialogs(id TEXT PRIMARY KEY, state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, digest TEXT, response TEXT);
        CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, status TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, customer TEXT, operation TEXT,
          reference TEXT, status TEXT, UNIQUE(operation,reference));
        CREATE TABLE IF NOT EXISTS effects(task TEXT PRIMARY KEY, kind TEXT);
        """)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def get(self, cid):
        row = self.db.execute("SELECT state FROM dialogs WHERE id=?", (cid,)).fetchone()
        return ConversationState(**json.loads(row[0])) if row else ConversationState()

    def save(self, cid, state):
        self.db.execute(
            "INSERT OR REPLACE INTO dialogs VALUES (?,?)", (cid, json.dumps(vars(state)))
        )


class Sandbox:
    def __init__(self, path=":memory:", knowledge=None, observer=None, answerer=None, cache=None):
        self.store = Journal(path)
        self.db = self.store.db
        h = Combined(knowledge)
        self.agent = SupportAgent(
            h,
            answerer if answerer is not None else LocalAnswer(),
            h,
            store=self.store,
            observer=observer,
            cache=cache if cache is not None else AnswerCache(),
            cache_version=("synthetic-kb-v1", "extractive-policy-v1"),
        )

    def close(self):
        self.db.close()

    def webhook(self, event):
        """Only message fields are trusted for conversation, never for authorizing actions."""
        keys = ("eventId", "conversationId", "message")
        if not all(
            isinstance(event.get(k), str) and 0 < len(event[k].strip()) <= 2000 for k in keys
        ):
            raise ValueError("invalid event")
        eid, cid, text = (event[k] for k in keys)
        language = event.get("language")
        if language is not None:
            if not isinstance(language, str) or len(language) > 16:
                raise ValueError("invalid language")
            language = language.lower().split("-")[0]
        digest = hashlib.sha256(json.dumps([cid, text, language]).encode()).hexdigest()
        with self.store.transaction():
            saved = self.db.execute(
                "SELECT digest,response FROM events WHERE id=?", (eid,)
            ).fetchone()
            if saved:
                if digest != saved[0]:
                    raise ValueError("event ID reused with other data")
                return {**json.loads(saved[1]), "replay": True}
            d = self.agent.handle(
                Inquiry(
                    text,
                    cid,
                    language=language,
                    cache_scope=("synthetic-tenant", "demo-app", cid),
                )
            )
            handoff = d.action is Action.ESCALATE
            if handoff:
                self.db.execute("INSERT INTO tickets VALUES (?,?)", (eid, "queued"))
            result = dict(
                action=d.action.value,
                answer=d.answer,
                clarifying_question=d.clarifying_question,
                escalate=handoff,
                skip_cache=d.cache_status == "bypass",
                cache_status=d.cache_status,
                sources=d.sources,
                confidence=d.confidence,
                ticket_id=eid if handoff else None,
                replay=False,
            )
            self.db.execute("INSERT INTO events VALUES (?,?,?)", (eid, digest, json.dumps(result)))
            return result

    def assign(self, ticket):
        with self.store.transaction():
            if not self.db.execute(
                "UPDATE tickets SET status='assigned' WHERE id=? AND status='queued'", (ticket,)
            ).rowcount:
                raise ValueError("no open ticket")

    def register(self, ticket, request, risk_clear):
        """Simulator of a trusted back office. No fields are taken from the chatbot."""
        if (
            not request.customer
            or not request.reference
            or not isinstance(request.operation, Operation)
        ):
            raise ValueError("missing trusted details")
        with self.store.transaction():
            if not self.db.execute(
                "SELECT 1 FROM tickets WHERE id=? AND status='assigned'", (ticket,)
            ).fetchone():
                raise ValueError("unassigned ticket")
            if request.operation is Operation.RESTRICTION:
                status = "review_with_check" if type(risk_clear) is bool else "missing_check"
            elif risk_clear is not True:
                status = "manual_review"
            elif request.operation is Operation.REFUND:
                status = "await_human"
            else:
                status = "simulated"
            self.db.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?)",
                (ticket, request.customer, request.operation.value, request.reference, status),
            )
            if status == "simulated":
                self.db.execute(
                    "INSERT INTO effects VALUES (?,?)", (ticket, request.operation.value)
                )
            return status

    def confirm_refund(self, ticket, request):
        """Trusted simulator call; the local dashboard is not real operator authorization."""
        if request.operation is not Operation.REFUND:
            raise ValueError("not a refund")
        with self.store.transaction():
            row = self.db.execute(
                "SELECT status FROM tasks WHERE id=? AND customer=? AND reference=? AND operation='refund'",
                (ticket, request.customer, request.reference),
            ).fetchone()
            if not row or row[0] not in ("await_human", "simulated"):
                raise ValueError("no eligible refund")
            if row[0] == "simulated":
                return "already_processed"
            self.db.execute("INSERT INTO effects VALUES (?,?)", (ticket, "refund"))
            self.db.execute("UPDATE tasks SET status='simulated' WHERE id=?", (ticket,))
            return "simulated"
