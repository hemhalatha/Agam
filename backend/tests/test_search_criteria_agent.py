import unittest
from unittest.mock import Mock, patch


class SearchCriteriaAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from langchain_core.messages import AIMessage

        with patch.dict("os.environ", {"OPENAI_API_KEY": "unused-test-key"}):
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
        with patch.object(self.agent, "structured_llm", parser):
            result = self.agent.search_criteria_agent(self.state)

        self.assertEqual(result["search_criteria"], {"city": "Austin"})
        self.assertEqual(result["messages"][0].tool_call_id, "search-1")
        self.assertIn("Austin", result["messages"][-1].content)
        self.assertIn("can't look up current listings", result["messages"][-1].content)

    def test_parser_failure_reports_unavailable_listings_without_details(self):
        parser = Mock()
        parser.invoke.side_effect = ValueError("parser detail")
        with patch.object(self.agent, "structured_llm", parser):
            result = self.agent.search_criteria_agent(self.state)

        self.assertEqual(result["messages"][0].tool_call_id, "search-1")
        self.assertIn("can't look up current listings", result["messages"][-1].content)
        self.assertNotIn("parser detail", result["messages"][-1].content)
