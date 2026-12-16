"""One offline business walkthrough using the actual journal and operation workflow."""

import json
import tempfile
from pathlib import Path

from .demo_admin import Operation, Request
from .observability import ListObserver
from .workflow import Sandbox


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def event(name, text, **fields):
    return dict(eventId=name, conversationId=name, message=text, language="en", **fields)


def run_tour():
    observer = ListObserver()
    with tempfile.TemporaryDirectory(prefix="support-case-tour-") as temporary:
        path = Path(temporary) / "synthetic.db"
        bot = Sandbox(path, observer=observer)
        try:
            faq = bot.webhook(event("knowledge", "Download invoice"))
            require(
                faq["action"] == "answer" and "receipt" in faq["sources"],
                "FAQ did not use the invoice article",
            )
            question = event("clarify", "I can't reschedule my booking")
            clarify = bot.webhook(question)
            require(clarify["action"] == "clarify", "ambiguous request was not clarified")
            followup = {**question, "eventId": "followup", "message": "I cannot find the button"}
            answer = bot.webhook(followup)
            require(
                answer["action"] == "answer" and "move" in answer["sources"],
                "follow-up context was lost",
            )
            unknown = bot.webhook(event("unknown", "What is the weather on Mars?"))
            require(unknown["escalate"], "unsupported request was not handed off")
            operations = {}
            for operation, text in (
                (Operation.PURCHASE, "My purchase never arrived"),
                (Operation.RENT, "My rental was not received"),
                (Operation.REFUND, "My card was charged twice"),
                (Operation.RESTRICTION, "Unfreeze my account"),
            ):
                ticket = operation.value
                incoming = event(ticket, text, approved=True)
                handoff = bot.webhook(incoming)
                require(handoff["escalate"], "operation request bypassed handoff")
                replay = bot.webhook(incoming)
                require(replay["replay"], "webhook replay not detected")
                request = Request(operation, "synthetic-order-" + ticket, "synthetic-customer")
                try:
                    bot.register(ticket, request, True)
                except ValueError:
                    assignment_required = True
                else:
                    raise RuntimeError("unassigned ticket accepted")
                bot.assign(ticket)
                status = bot.register(ticket, request, True)
                before = bot.db.execute(
                    "SELECT count(*) FROM effects WHERE task=?", (ticket,)
                ).fetchone()[0]
                record = dict(
                    handoff=handoff["action"],
                    webhook_replay=replay["replay"],
                    assignment_required=assignment_required,
                    after_check=status,
                    effects_before_approval=before,
                )
                if operation is Operation.REFUND:
                    require(
                        status == "await_human" and before == 0, "chat approval caused an effect"
                    )
                    bot.close()
                    bot = Sandbox(path, observer=observer)
                    record["after_human_confirmation"] = bot.confirm_refund(ticket, request)
                    bot.close()
                    bot = Sandbox(path, observer=observer)
                    record["confirmation_replay"] = bot.confirm_refund(ticket, request)
                    require(
                        record["confirmation_replay"] == "already_processed",
                        "refund replay duplicated work",
                    )
                elif operation is Operation.RESTRICTION:
                    require(
                        status == "review_with_check" and before == 0,
                        "restriction review unblocked an account",
                    )
                else:
                    require(
                        status == "simulated" and before == 1,
                        "fulfillment did not create one simulated effect",
                    )
                record["effects_final"] = bot.db.execute(
                    "SELECT count(*) FROM effects WHERE task=?", (ticket,)
                ).fetchone()[0]
                operations[ticket] = record
            risk_checks = {}
            for operation, risk in (
                (Operation.PURCHASE, False),
                (Operation.RENT, None),
                (Operation.REFUND, None),
            ):
                ticket = "risk-" + operation.value
                bot.webhook(event(ticket, "My purchase never arrived"))
                bot.assign(ticket)
                request = Request(operation, ticket, "synthetic-customer")
                status = bot.register(ticket, request, risk)
                require(
                    status == "manual_review", "unsafe or missing risk result authorized an effect"
                )
                risk_checks[operation.value] = status
            effects = bot.db.execute("SELECT count(*) FROM effects").fetchone()[0]
            require(effects == 3, "unexpected simulated effect count")
            return dict(
                knowledge=dict(action=faq["action"], sources=faq["sources"]),
                conversation=dict(
                    first=clarify["action"], followup=answer["action"], sources=answer["sources"]
                ),
                unsupported=unknown["action"],
                operations=operations,
                risk_checks=risk_checks,
                total_simulated_effects=effects,
                pipeline_events=sorted({item["event"] for item in observer.events}),
                boundary=(
                    "Synthetic local operations only; rule-based classifier and exact FAQ cache; "
                    "no trained classifier or live admin API."
                ),
            )
        finally:
            bot.close()


def main():
    print(json.dumps(run_tour(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
