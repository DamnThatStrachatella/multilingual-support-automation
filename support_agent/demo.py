"""Local CLI for synthetic requests. No network or external actions."""

import argparse

from .demo_admin import Operation, Request
from .observability import ListObserver
from .workflow import Sandbox


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", default=None)
    parser.add_argument("messages", nargs="*")
    args = parser.parse_args()
    obs = ListObserver()
    bot = Sandbox(observer=obs)
    try:
        cases = (
            [(args.lang, args.messages)]
            if args.messages
            else [
                ("es", ["¿Dónde puedo descargar la factura?"]),
                ("lv", ["Kā atcelt rezervāciju?"]),
                ("ru", ["Не могу перенести запись", "Не нашёл кнопку"]),
                ("ru", ["Не могу перенести запись", "Вижу две записи"]),
                ("en", ["My refund never arrived"]),
            ]
        )
        for idx, (lang, items) in enumerate(cases):
            print("---", lang or "auto")
            for n, q in enumerate(items):
                eid = f"{idx}-{n}"
                result = bot.webhook(
                    dict(conversationId=str(idx), eventId=eid, language=lang, message=q)
                )
                print(">", q)
                print(
                    result["action"],
                    result["answer"] or result["clarifying_question"] or "Queued for human review",
                    result["sources"],
                )
        if not args.messages:
            print("Separate request with a verified demo order")
            event = dict(
                conversationId="demo",
                eventId="demo",
                message="Дважды списали оплату",
                language="ru",
            )
            ticket = bot.webhook(event)["ticket_id"]
            bot.assign(ticket)
            req = Request(Operation.REFUND, "synthetic-order", "synthetic-customer")
            print("After review:", bot.register(ticket, req, True))
            print("Simulated operator approval:", bot.confirm_refund(ticket, req))
            print("Replay:", bot.confirm_refund(ticket, req))
    finally:
        bot.close()


if __name__ == "__main__":
    main()
