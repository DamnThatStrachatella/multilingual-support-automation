"""Show actual cache hits and invalidation offline; not a latency/cost benchmark."""

import json

from .cache import AnswerCache
from .multilingual import LocalAnswer
from .workflow import Sandbox


class CountingAnswer(LocalAnswer):
    def __init__(self):
        self.calls = 0

    def answer(self, question, contexts, language):
        self.calls += 1
        return super().answer(question, contexts, language)


def run():
    answerer = CountingAnswer()
    bot = Sandbox(answerer=answerer)
    now = [0.0]
    bot.agent.cache = AnswerCache(ttl_seconds=30, clock=lambda: now[0])
    records = []
    try:
        for i, stage in enumerate(["first", "repeat", "version_changed", "expired"]):
            if stage == "version_changed":
                bot.agent.cache_version = ("synthetic-kb-v2", "extractive-policy-v1")
            if stage == "expired":
                now[0] = 30
            result = bot.webhook(
                dict(
                    eventId=str(i),
                    conversationId="synthetic-cache-tour",
                    message="Download invoice",
                    language="en",
                )
            )
            records.append(
                dict(
                    stage=stage,
                    cache=result["cache_status"],
                    sources=result["sources"],
                    answer_calls=answerer.calls,
                )
            )
        return dict(
            records=records,
            generation_calls=answerer.calls,
            requests=len(records),
            network_calls=0,
            note="Simulated clock; fresh retrieval on every request. Not billed-token savings.",
        )
    finally:
        bot.close()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
