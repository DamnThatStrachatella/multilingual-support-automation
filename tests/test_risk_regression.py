import unittest

from support_agent.model_api import ModelAnswer, ModelConfig
from support_agent.workflow import Sandbox


class FrenchMissingOrderRegression(unittest.TestCase):
    def test_normalized_negative_delivery_never_calls_model(self):
        phrases = (
            "Je n’ai pas reçu ma commande",
            "Je n'ai pas recu ma commande",
            "Commande non reçue",
            "Mon achat est non reçu",
        )
        for query in phrases:
            with self.subTest(query=query):
                model = ModelAnswer(
                    ModelConfig("http://127.0.0.1:8000/v1", "fixture"),
                    lambda _: self.fail("risk must not reach model"),
                )
                bot = Sandbox(answerer=model)
                try:
                    result = bot.webhook(
                        {
                            "eventId": "risk",
                            "conversationId": "risk",
                            "message": query,
                            "language": "fr",
                        }
                    )
                    self.assertEqual(result["action"], "escalate")
                    self.assertEqual(model.calls, 0)
                finally:
                    bot.close()


if __name__ == "__main__":
    unittest.main()
