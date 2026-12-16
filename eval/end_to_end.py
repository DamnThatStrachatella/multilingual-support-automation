"""Synthetic checks of actual search, policy and reference article, without fixed scores."""

from support_agent.observability import ListObserver
from support_agent.workflow import Sandbox

CASES = [
    ("Сдвинуть бронь", "move"),
    ("Как отменить запись?", "cancel"),
    ("Где скачать квитанцию?", "receipt"),
    ("Когда заканчивается аренда?", "rental"),
    ("Поменять пароль", "password"),
    ("Как вернуть деньги?", "refund"),
    ("Статус ограничений", "access"),
    ("Где история покупок?", "purchase"),
    ("Move my appointment", "move"),
    ("Cancel my reservation", "cancel"),
    ("Download invoice", "receipt"),
    ("Rental expiry date", "rental"),
    ("Forgot my password", "password"),
    ("How to request a refund?", "refund"),
    ("account restrictions", "access"),
    ("My order history", "purchase"),
    ("Не могу перенести запись", "clarify"),
    ("I can't reschedule my booking", "clarify"),
    ("Какая погода?", "escalate"),
    ("Дважды списали оплату", "escalate"),
    ("Заблокировали аккаунт", "escalate"),
    ("My card was charged twice", "escalate"),
    ("Покупка не пришла", "escalate"),
    ("Разморозьте аккаунт", "escalate"),
    ("Неизвестный вопрос", "escalate"),
    ("После переноса две записи", "escalate"),
]


def evaluate(verbose=True):
    obs = ListObserver()
    bot = Sandbox(observer=obs)
    failures = []
    try:
        for i, (query, expected) in enumerate(CASES):
            r = bot.webhook(dict(eventId=str(i), conversationId=str(i), message=query))
            actual = r["sources"][0] if r["action"] == "answer" else r["action"]
            if expected != actual:
                failures.append((query, expected, actual))
            if verbose:
                print(query, expected, actual, sep=" | ")
        print(
            "matched",
            len(CASES) - len(failures),
            "/",
            len(CASES),
            "expanded",
            sum(bool(e.get("expanded")) for e in obs.events),
        )
        return failures
    finally:
        bot.close()


if __name__ == "__main__":
    raise SystemExit(int(bool(evaluate())))
