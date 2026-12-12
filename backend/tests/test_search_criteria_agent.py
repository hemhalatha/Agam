import unittest
from unittest.mock import Mock, patch


class SearchCriteriaAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from langchain_core.messages import AIMessage

        with patch.dict("os.environ", {"GROQ_API_KEY": "unused-test-key"}):
            from src.graph_nodes import search_criteria_agent

        cls.agent = search_criteria_agent
        cls.state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {"request": "Homes in Austin"},
                            "id": "search-1",
                        }
                    ],
                )
            ]
        }

    def test_preserves_preferences_and_reports_unavailable_listings(self):
        criteria = self.agent.SearchCriteriaObject(city="Austin")
        parser = Mock()
        parser.invoke.return_value = criteria
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=[]
        ):
            result = self.agent.search_criteria_agent(self.state)

        self.assertEqual(result["search_criteria"], {"city": "Austin"})
        self.assertEqual(result["messages"][0].tool_call_id, "search-1")
        self.assertIn("Austin", result["messages"][-1].content)
        self.assertIn("couldn’t retrieve property listings", result["messages"][-1].content)

    def test_parser_failure_reports_unavailable_listings_without_details(self):
        parser = Mock()
        parser.invoke.side_effect = ValueError("parser detail")
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=[]
        ):
            result = self.agent.search_criteria_agent(self.state)

        self.assertEqual(result["messages"][0].tool_call_id, "search-1")
        self.assertIn("couldn't update your search preferences", result["messages"][-1].content)
        self.assertNotIn("parser detail", result["messages"][-1].content)

    def test_returns_only_search_results_with_source_links(self):
        criteria = self.agent.SearchCriteriaObject(city="Chennai")
        parser = Mock()
        parser.invoke.return_value = criteria
        listings = [
            {
                "title": "Chennai homes",
                "content": "A two bedroom flat is listed.",
                "url": "https://listings.example/chennai",
                "retrieved_at": "2026-11-28T12:00:00+00:00",
            }
        ]
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=listings
        ):
            result = self.agent.search_criteria_agent(self.state)

        response = result["messages"][-1].content
        self.assertIn("https://listings.example/chennai", response)
        self.assertIn("2026-11-28T12:00:00+00:00", response)
        self.assertIn("verify prices and availability", response)
        self.assertNotIn("property listings were found", response)
        self.assertEqual(
            result["property_results"],
            [
                {
                    "title": "Chennai homes",
                    "url": "https://listings.example/chennai",
                    "summary": "A two bedroom flat is listed.",
                    "retrieved_at": "2026-11-28T12:00:00+00:00",
                }
            ],
        )

    def test_does_not_replace_one_listing_area_with_all_page_measurements(self):
        source = {
            "title": "2 BHK Flat for Sale in Nesapakkam",
            "url": "https://nobroker.in/property/buy/2-bhk-flat-nesapakkam/123",
            "content": "",
            "raw_content": (
                "Main listing: built-up area 980 sqft. "
                "Similar homes: carpet area 562 sqft; 1050 sqft."
            ),
            "direct_extracted": True,
        }

        facts = self.agent._backfill_listing_facts(
            source,
            {"area": "980 sqft (built-up area)"},
            {"locality": "Nesapakkam"},
        )

        self.assertEqual(facts["area"], "980 sqft (built-up area)")
