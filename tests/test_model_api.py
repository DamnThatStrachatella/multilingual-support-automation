import json
import unittest

from support_agent.domain import Action, RetrievedDoc
from support_agent.model_api import ModelAnswer, ModelConfig, ModelUnavailable
from support_agent.workflow import Sandbox


def reply(answer="Откройте раздел покупок и скачайте чек.", ids=None, finish="stop"):
    return {
        "choices": [
            {
                "finish_reason": finish,
                "message": {
                    "content": json.dumps(
                        {"answer": answer, "source_ids": ["receipt"] if ids is None else ids}
                    )
                },
            }
        ],
        "usage": {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
    }


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.cfg = ModelConfig("http://127.0.0.1:3456/v1", "explicit-model", max_calls=2)
        self.docs = [RetrievedDoc("receipt", "Откройте покупки и скачайте чек.")]

    def test_explicit_config_validation(self):
        for endpoint in (
            "http://remote.example/v1",
            "https://user:pass@example.com/v1",
            "https://example.com/v1?key=x",
            "file:///tmp/x",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                ModelConfig(endpoint, "model", "demo-key")
        with self.assertRaises(ValueError):
            ModelConfig("https://example.com/v1", "model")
        with self.assertRaises(ValueError):
            ModelConfig(self.cfg.base_url, "model", max_calls=0)

    def test_off_by_default(self):
        from unittest.mock import patch

        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(ModelConfig.from_env())

    def test_minimal_payload_usage_and_citations(self):
        seen = []

        def transport(payload):
            seen.append(payload)
            return reply()

        model = ModelAnswer(self.cfg, transport)
        self.assertIn("покупок", model.answer("Где чек?", self.docs, "ru"))
        self.assertEqual(model.last_source_ids, ["receipt"])
        self.assertEqual(model.last_usage["total_tokens"], 42)
        self.assertEqual(seen[0]["max_completion_tokens"], 512)
        self.assertFalse(seen[0]["stream"])
        self.assertNotIn("tools", seen[0])

    def test_bad_output_fails_closed(self):
        variants = [
            reply(ids=["unknown"]),
            reply(ids=[]),
            reply(answer=""),
            reply(finish="length"),
            {"choices": []},
        ]
        for output in variants:
            with self.subTest(output=output):
                model = ModelAnswer(self.cfg, lambda _, output=output: output)
                with self.assertRaises(ModelUnavailable):
                    model.answer("Где чек?", self.docs, "ru")
                self.assertEqual(model.calls, 1)
                self.assertEqual(model.last_source_ids, [])

    def test_failed_call_counts_no_retry_or_upstream_error_leak(self):
        def broken(_):
            raise RuntimeError("credential-should-not-leak")

        model = ModelAnswer(self.cfg, broken)
        for _ in range(2):
            with self.assertRaises(ModelUnavailable) as ctx:
                model.answer("Где чек?", self.docs, "ru")
            self.assertNotIn("credential", str(ctx.exception))
        with self.assertRaisesRegex(ModelUnavailable, "budget_exhausted"):
            model.answer("Где чек?", self.docs, "ru")
        self.assertEqual(model.calls, 2)

    def test_large_input_does_not_spend_call(self):
        model = ModelAnswer(self.cfg, lambda _: self.fail("must not call"))
        with self.assertRaises(ModelUnavailable):
            model.answer("x" * 2201, self.docs, "ru")
        self.assertEqual(model.calls, 0)

    def test_clarify_never_calls_model(self):
        model = ModelAnswer(self.cfg, lambda _: self.fail("must not call"))
        self.assertTrue(model.clarify("Не могу перенести запись", "ru", "clarify"))
        self.assertEqual(model.calls, 0)

    def test_failure_is_handoff_and_replay_does_not_retry(self):
        model = ModelAnswer(self.cfg, lambda _: {"choices": []})
        bot = Sandbox(answerer=model)
        self.addCleanup(bot.close)
        event = dict(
            conversationId="model",
            eventId="model-1",
            message="Где скачать квитанцию?",
            language="ru",
        )
        first = bot.webhook(event)
        self.assertEqual(first["action"], Action.ESCALATE.value)
        self.assertTrue(bot.webhook(event)["replay"])
        self.assertEqual(model.calls, 1)

    def test_risky_request_does_not_reach_model(self):
        model = ModelAnswer(self.cfg, lambda _: self.fail("must not call"))
        bot = Sandbox(answerer=model)
        self.addCleanup(bot.close)
        result = bot.webhook(
            dict(
                conversationId="risk",
                eventId="risk-1",
                message="Дважды списали оплату",
                language="ru",
            )
        )
        self.assertEqual(result["action"], "escalate")
        self.assertEqual(model.calls, 0)


if __name__ == "__main__":
    unittest.main()
