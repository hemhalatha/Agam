import os
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from src.util.property_search import PropertySearchUnavailable, search_properties


class PropertySearchTests(unittest.TestCase):
    def test_returns_limited_source_attributed_listings(self):
        client = Mock()
        client.search.return_value = {
            "results": [
                {
                    "title": "Homes in Chennai",
                    "url": "https://listings.example/properties",
                    "content": "Two bedroom homes are listed in Chennai.",
                    "score": 0.9,
                },
                {
                    "title": "Ignore invalid source",
                    "url": "javascript:alert(1)",
                    "content": "Invalid link",
                    "score": 0.8,
                },
            ]
        }

        listings = search_properties(
            "Find a two bedroom flat in Chennai",
            {"city": "Chennai", "min_bedroom": 2},
            client=client,
        )

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["url"], "https://listings.example/properties")
        self.assertTrue(listings[0]["retrieved_at"].endswith("+00:00"))
        self.assertIn("Find a two bedroom flat in Chennai", client.search.call_args.kwargs["query"])
        self.assertLessEqual(len(client.search.call_args.kwargs["query"]), 400)
        self.assertEqual(client.search.call_args.kwargs["search_depth"], "advanced")
        self.assertEqual(client.search.call_args.kwargs["max_results"], 5)
        self.assertFalse(client.search.call_args.kwargs["include_answer"])

    def test_reports_missing_configuration_without_calling_the_provider(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": ""}):
            with self.assertRaisesRegex(PropertySearchUnavailable, "TAVILY_API_KEY"):
                search_properties("Homes in Chennai", {"city": "Chennai"})

    def test_requires_a_city_or_region_before_searching(self):
        client = Mock()

        with self.assertRaisesRegex(ValueError, "city or region"):
            search_properties("Show me homes", {}, client=client)

        client.search.assert_not_called()
