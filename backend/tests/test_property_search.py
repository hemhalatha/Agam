import os
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from src.util.property_search import (
    PropertySearchUnavailable,
    _build_alternate_search_query,
    _is_category_search_result,
    discover_individual_property_pages,
    resolve_individual_listing_urls,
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
            {"results": []},
            {"results": []},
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
            self.assertEqual(call.kwargs["max_results"], 20)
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
        self.assertEqual(len(client.search.call_args_list), 4)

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
            RuntimeError("third provider query unavailable"),
            RuntimeError("fourth provider query unavailable"),
        ]

        listings = search_properties(
            "Find a two bedroom home in Chennai",
            {"city": "Chennai", "min_bedroom": 2},
            client=client,
        )

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["url"], "https://housing.com/chennai-home")

    def test_broad_search_keeps_more_than_the_old_twenty_result_ceiling(self):
        client = Mock()
        client.search.side_effect = [
            {"results": [
                {
                    "title": f"2 BHK house for sale in Chennai {search_index}-{index}",
                    "url": f"https://portal{search_index}.example/property/{index}",
                    "content": "2 BHK house for sale in Chennai",
                }
                for index in range(20)
            ]}
            for search_index in range(4)
        ]

        listings = search_properties(
            "Find a 2 BHK house for sale in Chennai",
            {"city": "Chennai", "min_bedroom": 2, "transaction_type": "sale"},
            client=client,
        )

        self.assertEqual(len(listings), 40)
        self.assertEqual(client.search.call_count, 4)

    def test_candidate_url_resolution_ignores_categories_and_other_hosts(self):
        client = Mock()
        client.search.return_value = {
            "results": [
                {
                    "title": "Flats for sale in Nesapakkam",
                    "url": "https://www.nobroker.in/flats-for-sale-in-nesapakkam",
                },
                {
                    "title": "2 BHK Flat in Maran Enclave for Sale in Nesapakkam",
                    "url": "https://other.example/property/123",
                },
                {
                    "title": "2 BHK Flat in Maran Enclave for Sale in Nesapakkam",
                    "url": "https://www.nobroker.in/property/flat/123",
                    "content": "Individual property listing.",
                },
            ]
        }

        resolved = resolve_individual_listing_urls(
            [
                {
                    "title": "2 BHK Flat in Maran Enclave for Sale in Nesapakkam",
                    "source_url": "https://www.nobroker.in/search?locality=nesapakkam",
                }
            ],
            client=client,
        )

        self.assertEqual(
            resolved["2 BHK Flat in Maran Enclave for Sale in Nesapakkam"]["url"],
            "https://www.nobroker.in/property/flat/123",
        )
        self.assertEqual(client.search.call_args.kwargs["include_domains"], ["nobroker.in"])

    def test_magicbricks_pppfs_results_page_is_classified_as_category(self):
        self.assertTrue(
            _is_category_search_result(
                "House for Sale in Nesapakkam, Chennai - 7 House in Nesapakkam",
                "https://www.magicbricks.com/independent-house-for-sale-in-nesapakkam-chennai-pppfs",
            )
        )

    def test_housing_budget_filter_page_maps_to_individual_listings(self):
        source_url = (
            "https://housing.com/in/buy/chennai/"
            "house-in-chennai-under-50-lakhs-M2P4bimjmco2m9afw0mU2z60w"
        )
        property_urls = [
            "https://housing.com/in/buy/resale/chennai/house-abc-123",
            "https://housing.com/in/buy/resale/chennai/house-def-456",
        ]
        client = Mock()
        client.map.return_value = {"results": property_urls}
        client.extract.return_value = {
            "results": [
                {
                    "url": url,
                    "raw_content": (
                        "2 BHK house for sale at ₹45 Lakhs in Nesapakkam. "
                        f"{index} Main Street."
                    ),
                }
                for index, url in enumerate(property_urls)
            ]
        }

        self.assertTrue(
            _is_category_search_result(
                "House for Sale in Nesapakkam, Chennai under 50 Lakhs", source_url
            )
        )
        pages = discover_individual_property_pages(
            client,
            [
                {
                    "title": "House for Sale in Nesapakkam, Chennai under 50 Lakhs",
                    "url": source_url,
                }
            ],
        )

        self.assertEqual([page["url"] for page in pages], property_urls)
        self.assertTrue(all(page["url"] != source_url for page in pages))

    def test_category_page_maps_and_extracts_individual_property_pages(self):
        source_url = "https://www.magicbricks.com/independent-house-for-sale-in-nesapakkam-chennai-pppfs"
        property_urls = [
            "https://www.magicbricks.com/propertyDetails/2-BHK-House-29-Lac",
            "https://www.magicbricks.com/propertyDetails/2-BHK-House-Call-Owner",
        ]
        client = Mock()
        client.map.return_value = {
            "results": [
                source_url,
                property_urls[0],
                "https://other.example/property/123",
                property_urls[1],
            ]
        }
        client.extract.return_value = {
            "results": [
                {"url": property_urls[0], "raw_content": "2 BHK house for ₹29.5 Lac."},
                {"url": property_urls[1], "raw_content": "2 BHK house, contact owner."},
            ]
        }

        pages = discover_individual_property_pages(
            client,
            [
                {
                    "title": "House for Sale in Nesapakkam, Chennai - 7 House in Nesapakkam",
                    "url": source_url,
                }
            ],
        )

        self.assertEqual([page["url"] for page in pages], property_urls)
        self.assertTrue(all(page["direct_extracted"] for page in pages))
        self.assertEqual(pages[0]["discovered_from"], source_url)
        client.extract.assert_called_once()
        self.assertEqual(client.map.call_args.kwargs["max_depth"], 1)

    def test_maps_multiple_category_pages_and_returns_more_than_five_direct_listings(self):
        categories = [
            {
                "title": f"Houses for sale in Chennai area {index}",
                "url": f"https://portal.example/search/{index}",
            }
            for index in range(3)
        ]
        direct_urls = [
            f"https://portal.example/property/{index}" for index in range(12)
        ]
        client = Mock()
        client.map.side_effect = [
            {"results": direct_urls[index * 4 : (index + 1) * 4]}
            for index in range(3)
        ]
        client.extract.return_value = {
            "results": [
                {"url": url, "raw_content": f"Individual house listing {index}"}
                for index, url in enumerate(direct_urls)
            ]
        }

        pages = discover_individual_property_pages(client, categories)

        self.assertEqual(len(pages), 12)
        self.assertEqual(client.map.call_count, 3)
        self.assertEqual({page["url"] for page in pages}, set(direct_urls))

    def test_reports_missing_configuration_without_calling_the_provider(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": ""}):
            with self.assertRaisesRegex(PropertySearchUnavailable, "TAVILY_API_KEY"):
                search_properties("Homes in Chennai", {"city": "Chennai"})

    def test_requires_a_city_or_region_before_searching(self):
        client = Mock()

        with self.assertRaisesRegex(ValueError, "city or region"):
            search_properties("Show me homes", {}, client=client)

        client.search.assert_not_called()
