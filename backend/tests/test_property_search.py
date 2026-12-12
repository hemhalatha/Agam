import os
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from src.util.property_search import (
    PropertySearchUnavailable,
    _build_alternate_search_query,
    search_properties,
)


class PropertySearchTests(unittest.TestCase):
    def test_searches_domain_groups_and_interleaves_candidates(self):
        client = Mock()
        client.search.side_effect = [
            {
                "results": [
                    {
                        "title": "Homes in Chennai",
                        "url": "https://99acres.com/properties",
                        "content": "Two bedroom homes are listed in Chennai.",
                        "score": 0.9,
                    },
                    {
                        "title": "Another 99acres listing",
                        "url": "https://magicbricks.com/chennai-home",
                        "content": "Another two bedroom home in Chennai.",
                        "score": 0.85,
                    },
                    {
                        "title": "Ignore invalid source",
                        "url": "javascript:alert(1)",
                        "content": "Invalid link",
                        "score": 0.8,
                    },
                ]
            },
            {
                "results": [
                    {
                        "title": "Homes in Chennai from another portal",
                        "url": "https://nobroker.in/chennai-homes",
                        "content": "Two bedroom homes are listed in Chennai.",
                        "score": 0.8,
                    }
                ]
            },
        ]

        listings = search_properties(
            "Find a two bedroom flat in Chennai",
            {"city": "Chennai", "min_bedroom": 2},
            client=client,
        )

        self.assertEqual(len(listings), 3)
        self.assertEqual(listings[0]["url"], "https://99acres.com/properties")
        self.assertEqual(listings[1]["url"], "https://nobroker.in/chennai-homes")
        self.assertEqual(listings[2]["url"], "https://magicbricks.com/chennai-home")
        self.assertTrue(listings[0]["retrieved_at"].endswith("+00:00"))
        self.assertIn(
            "Find a two bedroom flat in Chennai",
            client.search.call_args_list[0].kwargs["query"],
        )
        self.assertLessEqual(len(client.search.call_args_list[0].kwargs["query"]), 400)
        for call in client.search.call_args_list:
            self.assertEqual(call.kwargs["search_depth"], "advanced")
            self.assertEqual(call.kwargs["max_results"], 10)
            self.assertEqual(call.kwargs["include_domains_mode"], "prefer")
            self.assertFalse(call.kwargs["include_answer"])
        self.assertEqual(
            client.search.call_args_list[0].kwargs["include_domains"],
            ("99acres.com", "magicbricks.com"),
        )
        self.assertEqual(
            client.search.call_args_list[1].kwargs["include_domains"],
            ("housing.com", "nobroker.in"),
        )

    def test_alternate_query_preserves_range_in_original_request(self):
        query = _build_alternate_search_query(
            "Find a 2-3 BHK house for sale near Nesapakkam under 80 lakhs",
            {
                "min_bedroom": 3,
                "transaction_type": "sale",
                "locality": "Nesapakkam",
                "city": "Chennai",
                "max_price": 8_000_000,
            },
        )

        self.assertIn("2-3 BHK", query)
        self.assertNotIn("3+ BHK", query)
        self.assertIn("Nesapakkam", query)
        self.assertIn("Chennai", query)

    def test_returns_results_from_second_domain_group_if_first_search_fails(self):
        client = Mock()
        client.search.side_effect = [
            RuntimeError("first provider group unavailable"),
            {
                "results": [
                    {
                        "title": "Two bedroom home in Chennai",
                        "url": "https://housing.com/chennai-home",
                        "content": "Two bedroom house for sale in Chennai.",
                    }
                ]
            },
        ]

        listings = search_properties(
            "Find a two bedroom home in Chennai",
            {"city": "Chennai", "min_bedroom": 2},
            client=client,
        )

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["url"], "https://housing.com/chennai-home")

    def test_reports_missing_configuration_without_calling_the_provider(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": ""}):
            with self.assertRaisesRegex(PropertySearchUnavailable, "TAVILY_API_KEY"):
                search_properties("Homes in Chennai", {"city": "Chennai"})

    def test_requires_a_city_or_region_before_searching(self):
        client = Mock()

        with self.assertRaisesRegex(ValueError, "city or region"):
            search_properties("Show me homes", {}, client=client)

        client.search.assert_not_called()
