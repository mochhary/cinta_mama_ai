import unittest

from app.main import ollama_usage_details


class LangfuseUsageDetailsTests(unittest.TestCase):
    def test_ollama_token_counts_match_langfuse_v2_usage_details(self):
        self.assertEqual(
            ollama_usage_details({"prompt_eval_count": 12, "eval_count": 7}),
            {"input": 12, "output": 7},
        )

    def test_missing_token_counts_return_no_usage_details(self):
        self.assertEqual(ollama_usage_details({"prompt_eval_count": 12}), {})


if __name__ == "__main__":
    unittest.main()
