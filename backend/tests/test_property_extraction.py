import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from src.util.property_extraction import (
    reset_property_extraction_state,
    run_adaptive_property_extraction,
)


def make_sources(count, text_length=700):
    return [
        {
            "source_index": index,
            "source_url": f"https://portal.example/property/{index}",
            "title": f"Property {index}",
            "page_text": f"2 BHK house for sale. Price ₹45 Lakhs. {'Details ' * text_length}",
        }
        for index in range(count)
    ]


def successful_response(source_batch):
    listings = [
        {"source_index": source["source_index"], "candidate_title": source["title"]}
        for source in source_batch
    ]
    raw = SimpleNamespace(
        usage_metadata={"input_tokens": 100, "output_tokens": 50},
        response_metadata={"finish_reason": "stop"},
    )
    return {"raw": raw, "parsed": {"listings": listings}, "parsing_error": None}


class PropertyExtractionTests(unittest.TestCase):
    def setUp(self):
        reset_property_extraction_state()

    def run_extraction(self, sources, primary, fallback=None, **options):
        return run_adaptive_property_extraction(
            sources=sources,
            primary=primary,
            fallback=fallback,
            system_prompt="Extract source-supported listing details as JSON.",
            config={},
            logger=Mock(),
            **{
                "max_sources_per_batch": 5,
                "max_input_tokens": 9000,
                "max_output_tokens": 4096,
                "expected_output_tokens_per_source": 600,
                "primary_min_interval_seconds": 0,
                "fallback_min_interval_seconds": 0,
                "sleep_fn": lambda _: None,
                **options,
            },
        )

    def test_adaptive_batches_process_all_forty_candidates(self):
        sources = make_sources(40, text_length=2)
        primary = Mock()
        primary.invoke.side_effect = lambda messages, config=None: successful_response(
            __import__("json").loads(messages[1]["content"])
        )

        result = self.run_extraction(sources, primary)

        self.assertEqual(len(result["listings"]), 40)
        self.assertEqual(result["metrics"]["successful_batches"], 8)
        self.assertEqual(result["metrics"]["failed_batches"], 0)
        self.assertEqual(result["metrics"]["provider_calls"], {"groq": 8, "gemini": 0})
        self.assertEqual(result["metrics"]["output_tokens_actual"], 400)

    def test_payload_and_truncated_batches_split_without_reprocessing_successes(self):
        sources = make_sources(10, text_length=2)
        primary = Mock()
        calls = []

        def invoke(messages, config=None):
            import json

            batch = json.loads(messages[1]["content"])
            indices = [source["source_index"] for source in batch]
            calls.append(indices)
            if indices == [5, 6, 7, 8, 9]:
                error = RuntimeError("payload too large")
                error.status_code = 413
                raise error
            if len(batch) > 2:
                return {
                    "raw": SimpleNamespace(
                        usage_metadata={}, response_metadata={"finish_reason": "length"}
                    ),
                    "parsed": None,
                    "parsing_error": None,
                }
            return successful_response(batch)

        primary.invoke.side_effect = invoke
        result = self.run_extraction(sources, primary)

        self.assertEqual(
            sorted(item["source_index"] for item in result["listings"]),
            list(range(10)),
        )
        self.assertEqual(calls.count([0, 1, 2, 3, 4]), 1)
        self.assertIn([5, 6], calls)
        self.assertIn([7, 8, 9], calls)
        self.assertEqual(result["metrics"]["successful_batches"], 6)
        self.assertEqual(result["metrics"]["failed_batches"], 0)

    def test_raw_length_finish_reason_is_split_even_when_structured_parse_failed(self):
        sources = make_sources(2, text_length=2)
        primary = Mock()
        calls = []

        def invoke(messages, config=None):
            import json

            batch = json.loads(messages[1]["content"])
            calls.append([source["source_index"] for source in batch])
            if len(batch) == 2:
                return {
                    "raw": SimpleNamespace(
                        usage_metadata={"input_tokens": 900, "output_tokens": 4096},
                        response_metadata={"finish_reason": "length"},
                    ),
                    "parsed": None,
                    "parsing_error": ValueError("incomplete JSON"),
                }
            return successful_response(batch)

        primary.invoke.side_effect = invoke
        result = self.run_extraction(sources, primary)

        self.assertEqual(len(result["listings"]), 2)
        self.assertEqual(calls, [[0, 1], [0], [1]])
        self.assertEqual(result["metrics"]["failed_batches"], 0)

    def test_rate_limit_retries_with_backoff_then_uses_controlled_fallback(self):
        source = make_sources(1, text_length=2)
        primary = Mock()
        limited = RuntimeError("rate limited")
        limited.status_code = 429
        primary.invoke.side_effect = limited
        fallback = Mock()
        fallback.invoke.side_effect = lambda messages, config=None: successful_response(
            __import__("json").loads(messages[1]["content"])
        )
        sleeps = []

        result = self.run_extraction(
            source,
            primary,
            fallback,
            sleep_fn=sleeps.append,
            max_provider_attempts=2,
            backoff_base_seconds=0.25,
        )

        self.assertEqual(len(result["listings"]), 1)
        self.assertEqual(primary.invoke.call_count, 2)
        fallback.invoke.assert_called_once()
        self.assertEqual(sleeps, [0.25])
        self.assertEqual(result["metrics"]["provider_calls"], {"groq": 2, "gemini": 1})

    def test_failed_fallback_does_not_erase_successful_batches_or_repeat_fallback(self):
        sources = make_sources(6, text_length=2)
        primary = Mock()
        limited = RuntimeError("rate limited")
        limited.status_code = 429

        def invoke_primary(messages, config=None):
            import json

            batch = json.loads(messages[1]["content"])
            if batch[0]["source_index"] == 5:
                raise limited
            return successful_response(batch)

        primary.invoke.side_effect = invoke_primary
        fallback = Mock()
        fallback.invoke.side_effect = RuntimeError("Gemini unavailable")

        result = self.run_extraction(
            sources,
            primary,
            fallback,
            max_sources_per_batch=5,
            max_provider_attempts=1,
        )

        self.assertEqual(
            [item["source_index"] for item in result["listings"]], list(range(5))
        )
        self.assertEqual(result["metrics"]["successful_batches"], 1)
        self.assertEqual(result["metrics"]["failed_batches"], 1)
        fallback.invoke.assert_called_once()


if __name__ == "__main__":
    unittest.main()
