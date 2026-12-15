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
        self.assertIn("kept your existing search filters", result["messages"][-1].content)
        self.assertNotIn("parser detail", result["messages"][-1].content)

    def test_explicit_clear_removes_only_selected_saved_preference(self):
        from langchain_core.messages import AIMessage

        state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {"request": "clear my budget"},
                            "id": "clear-budget",
                        }
                    ],
                )
            ],
            "search_criteria": {
                "city": "Chennai",
                "locality": "Nesapakkam",
                "localities": ["Nesapakkam"],
                "min_bedroom": 3,
                "max_price": 8_000_000,
            },
        }
        parser = Mock()
        parser.invoke.return_value = self.agent.SearchCriteriaObject(
            city="Chennai", clear_fields=["price"]
        )
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=[]
        ) as search:
            result = self.agent.search_criteria_agent(state)

        criteria_used = search.call_args.args[1]
        self.assertIsNone(criteria_used.get("max_price"))
        self.assertEqual(criteria_used.get("min_bedroom"), 3)
        self.assertEqual(criteria_used.get("locality"), "Nesapakkam")
        self.assertNotIn("clear_fields", result["search_criteria"])

    def test_repeating_saved_city_does_not_clear_its_locality(self):
        criteria = self.agent.update_search_criteria(
            {
                "city": "Chennai",
                "locality": "Nesapakkam",
                "localities": ["Nesapakkam"],
            },
            {"city": "Chennai"},
        )

        self.assertEqual(criteria["locality"], "Nesapakkam")
        self.assertEqual(criteria["localities"], ["Nesapakkam"])

    def test_missing_fact_is_unverified_but_explicit_constraint_violation_is_rejected(self):
        result = {
            "title": "2 BHK independent house in Chennai",
            "url": "https://listings.example/home-1",
            "content": "2 BHK independent house in Chennai, for sale.",
        }
        criteria = {
            "city": "Chennai",
            "min_bedroom": 2,
            "max_price": 8_000_000,
            "transaction_type": "sale",
        }

        status, reason, _ = self.agent._listing_match_status(
            result,
            {"exact_location": "Chennai", "bhk": "2 BHK", "transaction_type": "sale"},
            criteria,
        )
        self.assertEqual(status, "unverified")
        self.assertEqual(reason, "price_not_stated_or_unparseable")

        status, reason, _ = self.agent._listing_match_status(
            result,
            {
                "exact_location": "Chennai",
                "bhk": "2 BHK",
                "transaction_type": "sale",
                "price": "₹1 crore",
            },
            criteria,
        )
        self.assertEqual(status, "rejected")
        self.assertEqual(reason, "above_maximum_price")

        status, reason, _ = self.agent._listing_match_status(
            result,
            {
                "exact_location": "Chennai",
                "bhk": "2-3 BHK",
                "transaction_type": "sale",
                "price": "₹70 Lakhs",
            },
            {**criteria, "max_bedroom": 2},
        )
        self.assertEqual(status, "unverified")
        self.assertEqual(reason, "bedroom_range_overlaps_constraint")

    def test_ambiguous_source_configs_are_unverified_and_explicit_price_violation_rejected(self):
        result = {
            "title": "House for Sale in Nesapakkam, Chennai",
            "url": "https://listings.example/search-result",
            "content": (
                "3 BHK independent house for sale in Nesapakkam, Chennai, "
                "₹70 Lakhs. Also see a 2 BHK house."
            ),
        }
        criteria = {
            "locality": "Nesapakkam",
            "localities": ["Nesapakkam"],
            "location_relation": "near",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_bedroom": 2,
            "max_price": 8_000_000,
        }

        status, reason, _ = self.agent._listing_match_status(
            result,
            {"exact_location": "Nesapakkam, Chennai", "transaction_type": "sale"},
            criteria,
        )

        self.assertEqual(status, "unverified")
        self.assertEqual(reason, "bedroom_range_overlaps_constraint")

        result["content"] = "2 BHK house in Nesapakkam for sale, priced at ₹1.91 Cr."
        status, reason, _ = self.agent._listing_match_status(result, {}, criteria)
        self.assertEqual(status, "rejected")
        self.assertEqual(reason, "above_maximum_price")

    def test_indian_price_formats_ignore_per_square_foot_emi_and_deposit_amounts(self):
        cases = {
            "₹65 Lac": [6_500_000],
            "85 Lakhs": [8_500_000],
            "₹1.2 Cr": [12_000_000],
            "₹65-85 Lakhs": [6_500_000, 8_500_000],
            "Price ₹65 Lakhs; ₹8,000/sq.ft.; EMI ₹52,000/month; deposit ₹1 Lac": [
                6_500_000
            ],
            "₹65 Lakhs; ₹52,000/month EMI; ₹1 Lac security deposit": [6_500_000],
            "Security deposit of ₹1 Lac; EMI of ₹52,000/month; price ₹65 Lakhs": [
                6_500_000
            ],
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(self.agent._price_amounts_in_rupees(source), expected)

    def test_price_range_crossing_budget_is_unverified_not_rejected(self):
        result = {
            "title": "2 BHK house in Nesapakkam",
            "url": "https://listings.example/home-range",
            "content": "2 BHK house for sale, asking ₹65-85 Lakhs.",
        }
        criteria = {
            "locality": "Nesapakkam",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_bedroom": 2,
            "max_price": 8_000_000,
        }

        status, reason, _ = self.agent._listing_match_status(
            result,
            {"exact_location": "Nesapakkam", "transaction_type": "sale"},
            criteria,
        )

        self.assertEqual((status, reason), ("unverified", "price_range_overlaps_constraint"))

    def test_only_price_per_area_and_emi_are_not_confirmed_total_prices(self):
        result = {
            "title": "2 BHK house in Chennai",
            "url": "https://listings.example/price-per-area",
            "content": "2 BHK house for sale in Chennai. ₹8,000/sq.ft.; EMI ₹52,000/month.",
        }
        criteria = {
            "city": "Chennai",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_price": 8_000_000,
        }

        status, reason, _ = self.agent._listing_match_status(
            result,
            {"exact_location": "Chennai", "bhk": "2 BHK", "transaction_type": "sale"},
            criteria,
        )

        self.assertEqual((status, reason), ("unverified", "price_not_stated_or_unparseable"))

    def test_grounded_bhk_and_price_take_priority_over_other_source_mentions(self):
        result = {
            "title": "2 BHK house in Nesapakkam",
            "url": "https://listings.example/home-grounded",
            "content": (
                "The linked home has 2 BHK for sale at ₹70 Lakhs. "
                "Nearby options include 3 BHK homes at ₹95 Lakhs."
            ),
        }
        details = {
            "exact_location": "Nesapakkam",
            "bhk": "2 BHK",
            "transaction_type": "sale",
            "price": "₹70 Lakhs",
        }
        criteria = {
            "localities": ["Nesapakkam"],
            "location_relation": "exact",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_bedroom": 2,
            "max_price": 8_000_000,
        }

        status, reason, _ = self.agent._listing_match_status(result, details, criteria)

        self.assertEqual((status, reason), ("verified", None))

    def test_confirmed_bedroom_violation_skips_expensive_geocoding(self):
        result = {
            "title": "4 BHK house in KK Nagar",
            "url": "https://listings.example/4bhk-home",
            "content": "4 BHK house for sale in KK Nagar.",
        }
        details = {"bhk": "4 BHK", "transaction_type": "sale"}
        criteria = {
            "locality": "Nesapakkam",
            "location_relation": "near",
            "min_bedroom": 2,
            "max_bedroom": 3,
            "transaction_type": "sale",
        }

        with patch.object(self.agent, "geocode_locality") as geocode:
            status, reason, _ = self.agent._listing_match_status(result, details, criteria)

        self.assertEqual((status, reason), ("rejected", "bedroom_range_exceeded"))
        geocode.assert_not_called()

    def test_duplicate_listing_urls_keep_the_record_with_more_grounded_facts(self):
        sparse = {
            "result": {"url": "https://portal.example/home/?utm_source=search"},
            "details": {"bhk": "2 BHK"},
            "field_evidence": {"bhk": {"quote": "2 BHK"}},
        }
        complete = {
            "result": {"url": "https://portal.example/home/", "raw_content": "source"},
            "details": {"bhk": "2 BHK", "price": "₹65 Lac", "exact_location": "Porur"},
            "field_evidence": {
                "bhk": {"quote": "2 BHK"},
                "price": {"quote": "₹65 Lac"},
                "exact_location": {"quote": "Porur"},
            },
        }

        unique = self.agent._dedupe_candidate_records([sparse, complete])

        self.assertEqual(unique, [complete])

    def test_partial_candidate_rank_prefers_more_field_evidence(self):
        weak = {
            "details": {"field_evidence": {"bhk": {}}, "bhk": "2 BHK"},
        }
        strong = {
            "details": {
                "field_evidence": {"bhk": {}, "price": {}, "exact_location": {}},
                "bhk": "2 BHK",
                "price": "₹65 Lac",
                "exact_location": "Porur",
                "transaction_type": "sale",
            },
        }

        self.assertGreater(
            self.agent._property_result_rank(strong),
            self.agent._property_result_rank(weak),
        )

    def test_category_page_url_cannot_be_used_as_an_individual_listing_url(self):
        category = {
            "title": "Flats under 80 lakhs in Nesapakkam",
            "url": "https://portal.example/search?locality=nesapakkam",
            "content": "A 2 BHK house in Nesapakkam. ₹60 lakhs.",
        }

        self.assertIsNone(
            self.agent._verified_candidate_url(
                category,
                False,
                "https://portal.example/search?locality=nesapakkam",
            )
        )

    def test_magicbricks_search_url_is_not_admitted_as_an_individual_listing(self):
        category = {
            "title": "House for Sale in Nesapakkam, Chennai - 7 House in Nesapakkam",
            "url": "https://www.magicbricks.com/independent-house-for-sale-in-nesapakkam-chennai-pppfs",
            "content": "Search results for homes in Nesapakkam.",
        }

        self.assertTrue(self.agent._looks_like_category_page(category))
        self.assertIsNone(
            self.agent._verified_candidate_url(category, True, category["url"])
        )

    def test_housing_under_50_lakhs_filter_url_is_not_an_individual_listing(self):
        category = {
            "title": "House for Sale in Nesapakkam, Chennai under 50 Lakhs",
            "url": (
                "https://housing.com/in/buy/chennai/"
                "house-in-chennai-under-50-lakhs-M2P4bimjmco2m9afw0mU2z60w"
            ),
            "content": "Homes for sale in Chennai under ₹50 lakhs.",
        }

        self.assertTrue(self.agent._looks_like_category_page(category))
        status, reason, _ = self.agent._listing_match_status(category, {}, {})
        self.assertEqual((status, reason), ("rejected", "category_page"))
        self.assertIsNone(
            self.agent._verified_candidate_url(category, True, category["url"])
        )

    def test_nearby_distance_uses_radius_and_unavailable_geocoding_is_unverified(self):
        result = {
            "title": "2 BHK house in KK Nagar, Chennai",
            "url": "https://listings.example/home-kk",
            "content": "2 BHK house in KK Nagar, Chennai for sale.",
        }
        details = {
            "exact_location": "KK Nagar, Chennai",
            "bhk": "2 BHK",
            "transaction_type": "sale",
        }
        criteria = {
            "locality": "Nesapakkam",
            "localities": ["Nesapakkam"],
            "location_relation": "near",
            "city": "Chennai",
            "transaction_type": "sale",
            "min_bedroom": 2,
        }
        with patch.object(self.agent, "geocode_locality", return_value=object()), patch.object(
            self.agent, "distance_km", return_value=6.2
        ), patch.object(self.agent, "near_radius_km", return_value=5.0):
            status, reason, distance = self.agent._listing_match_status(
                result, details, criteria
            )
        self.assertEqual((status, reason), ("rejected", "outside_nearby_radius"))
        self.assertEqual(distance, 6.2)

        with patch.object(self.agent, "geocode_locality", return_value=None):
            status, reason, distance = self.agent._listing_match_status(
                result, details, criteria
            )
        self.assertEqual((status, reason), ("unverified", "nearby_distance_unavailable"))
        self.assertIsNone(distance)

    def test_url_supported_location_is_used_for_nearby_distance(self):
        result = {
            "title": "2 BHK flat in Porur",
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-porur-chennai/id/detail",
            "content": "2 BHK flat for sale in Porur, Chennai.",
        }
        details = {
            "exact_location": "Porur, Chennai",
            "bhk": "2 BHK",
            "transaction_type": "sale",
            "price": "₹70 Lakhs",
            "location_provenance": {
                "status": "url_supported",
                "locality": "Porur",
                "city": "Chennai",
                "state": "",
                "pincode": "",
                "landmarks": [],
                "evidence": [],
            },
        }
        criteria = {
            "localities": ["Nesapakkam"],
            "location_relation": "near",
            "city": "Chennai",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_price": 8_000_000,
        }
        with patch.object(self.agent, "geocode_locality", return_value=object()), patch.object(
            self.agent, "distance_km", return_value=4.2
        ), patch.object(self.agent, "near_radius_km", return_value=5.0):
            status, reason, distance = self.agent._listing_match_status(result, details, criteria)

        self.assertEqual((status, reason), ("verified", None))
        self.assertEqual(distance, 4.2)

    def test_city_only_evidence_does_not_stand_in_for_requested_locality(self):
        result = {
            "title": "2 BHK house in Chennai",
            "url": "https://listings.example/home/chennai",
            "content": "2 BHK house for sale in Chennai.",
        }
        details = {
            "exact_location": "Chennai",
            "location_provenance": {
                "status": "verified_address",
                "locality": "",
                "city": "Chennai",
                "state": "",
                "pincode": "",
                "landmarks": [],
                "evidence": [],
            },
        }
        criteria = {
            "localities": ["Nesapakkam"],
            "location_relation": "near",
            "city": "Chennai",
            "min_bedroom": 2,
        }

        with patch.object(self.agent, "geocode_locality") as geocode:
            status, reason, _ = self.agent._listing_match_status(result, details, criteria)

        self.assertEqual((status, reason), ("unverified", "missing_exact_location"))
        geocode.assert_not_called()

    def test_conflicting_location_stays_unverified_without_bypassing_budget(self):
        result = {
            "title": "2 BHK flat in Porur",
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-porur-chennai/id/detail",
            "content": "2 BHK flat for sale.",
        }
        details = {
            "exact_location": "Chitlapakkam, Chennai",
            "bhk": "2 BHK",
            "transaction_type": "sale",
            "price": "₹70 Lakhs",
            "location_provenance": {"status": "conflicting", "locality": "Chitlapakkam"},
        }
        criteria = {
            "localities": ["Nesapakkam"],
            "location_relation": "near",
            "city": "Chennai",
            "transaction_type": "sale",
            "min_bedroom": 2,
            "max_price": 8_000_000,
        }

        status, reason, _ = self.agent._listing_match_status(result, details, criteria)
        self.assertEqual((status, reason), ("unverified", "conflicting_location_evidence"))

        details["price"] = "₹1.5 Crores"
        status, reason, _ = self.agent._listing_match_status(result, details, criteria)
        self.assertEqual((status, reason), ("rejected", "above_maximum_price"))

    def test_fact_evidence_must_quote_its_value_from_the_candidate_block(self):
        facts = self.agent.PropertyListingFacts(
            source_index=0,
            is_specific_listing=True,
            candidate_text="2 BHK house in Chennai for ₹60 lakhs.",
            bhk="3 BHK",
            field_evidence={"bhk": "2 BHK"},
        )

        values, evidence = self.agent._ground_listing_facts(
            facts, facts.candidate_text, "https://portal.example/home"
        )

        self.assertEqual(values, {})
        self.assertEqual(evidence, {})

    def test_property_type_is_extracted_with_source_evidence(self):
        facts = self.agent.PropertyListingFacts(
            source_index=0,
            is_specific_listing=True,
            candidate_text="2 BHK independent house for sale in Nesapakkam.",
            property_type="Independent house",
            field_evidence={"property_type": "independent house"},
        )

        values, evidence = self.agent._ground_listing_facts(
            facts,
            facts.candidate_text,
            "https://portal.example/nesapakkam-home",
            facts.candidate_text,
        )

        self.assertEqual(values, {"property_type": "Independent house"})
        self.assertEqual(evidence["property_type"]["quote"], "independent house")

    def test_source_quote_matching_handles_html_entities_and_inline_markup(self):
        source_text = (
            "Find <strong>2 BHK</strong> house for sale&nbsp;in Nesapakkam, "
            "Chennai – price ₹80&nbsp;Lakhs."
        )
        candidate_excerpt = (
            "2 BHK house for sale in Nesapakkam, Chennai – price ₹80 Lakhs."
        )

        self.assertTrue(self.agent._text_contains_quote(source_text, candidate_excerpt))
        self.assertFalse(
            self.agent._text_contains_quote(source_text, candidate_excerpt + " fabricated claim")
        )

        facts = self.agent.PropertyListingFacts(
            source_index=0,
            is_specific_listing=True,
            candidate_text=candidate_excerpt,
            price="₹80 Lakhs",
            field_evidence={"price": "₹80&nbsp;Lakhs"},
        )
        values, evidence = self.agent._ground_listing_facts(
            facts, candidate_excerpt, "https://portal.example/nesapakkam-home"
        )
        self.assertEqual(values, {"price": "₹80 Lakhs"})
        self.assertEqual(evidence["price"]["quote"], "₹80&nbsp;Lakhs")

    def test_compacted_excerpt_is_recovered_only_when_tokens_remain_source_ordered(self):
        source_text = (
            "2 BHK independent house for sale. Available immediately. "
            "The property is in Nesapakkam and costs ₹75 Lakhs."
        )
        compacted_excerpt = (
            "2 BHK independent house for sale.\n"
            "The property is in Nesapakkam and costs ₹75 Lakhs."
        )

        self.assertFalse(self.agent._text_contains_quote(source_text, compacted_excerpt))
        self.assertTrue(
            self.agent._is_ordered_source_excerpt(source_text, compacted_excerpt)
        )
        self.assertFalse(
            self.agent._is_ordered_source_excerpt(
                source_text, "2 BHK fabricated independent house for sale"
            )
        )
        self.assertFalse(
            self.agent._is_ordered_source_excerpt(
                source_text, "₹75 Lakhs Nesapakkam"
            )
        )

    def test_candidate_fact_evidence_must_also_exist_in_original_source(self):
        facts = self.agent.PropertyListingFacts(
            source_index=0,
            is_specific_listing=True,
            candidate_text="2 BHK house for sale in Nesapakkam at ₹75 Lakhs.",
            bhk="2 BHK",
            price="₹75 Lakhs",
            field_evidence={"bhk": "2 BHK", "price": "₹75 Lakhs"},
        )

        values, evidence = self.agent._ground_listing_facts(
            facts,
            facts.candidate_text,
            "https://portal.example/nesapakkam-home",
            "2 BHK house for sale in Nesapakkam at ₹70 Lakhs.",
        )

        self.assertEqual(values, {"bhk": "2 BHK"})
        self.assertEqual(set(evidence), {"bhk"})

    def test_pipeline_keeps_source_grounded_candidate_with_compacted_excerpt(self):
        from langchain_core.messages import AIMessage

        state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {
                                "request": "Find 2 BHK house for sale in Nesapakkam under 80 lakhs"
                            },
                            "id": "compacted-candidate",
                        }
                    ],
                )
            ]
        }
        source = {
            "title": "2 BHK house for sale in Nesapakkam",
            "url": "https://portal.example/property/nesapakkam-home",
            "content": (
                "2 BHK independent house for sale in Nesapakkam, Chennai. "
                "Available immediately. The price is ₹70 Lakhs."
            ),
            "raw_content": (
                "2 BHK independent house for sale in Nesapakkam, Chennai. "
                "Available immediately. The price is ₹70 Lakhs."
            ),
            "direct_extracted": True,
            "retrieved_at": "2026-12-14T00:00:00+00:00",
        }
        criteria_parser = Mock()
        criteria_parser.invoke.return_value = self.agent.SearchCriteriaObject(
            locality="Nesapakkam",
            localities=["Nesapakkam"],
            city="Chennai",
            transaction_type="sale",
            min_bedroom=2,
            max_bedroom=2,
            max_price=8_000_000,
        )
        fact_parser = Mock()
        fact_parser.invoke.return_value = self.agent.PropertyListingFactsResponse(
            listings=[
                self.agent.PropertyListingFacts(
                    source_index=0,
                    is_specific_listing=True,
                    page_type="individual_listing",
                    candidate_title=source["title"],
                    candidate_text=(
                        "2 BHK independent house for sale in Nesapakkam, Chennai.\n"
                        "The price is ₹70 Lakhs."
                    ),
                    bhk="2 BHK",
                    exact_location="Nesapakkam, Chennai",
                    transaction_type="for sale",
                    price="₹70 Lakhs",
                    field_evidence={
                        "bhk": "2 BHK",
                        "exact_location": "Nesapakkam, Chennai",
                        "transaction_type": "for sale",
                        "price": "₹70 Lakhs",
                    },
                )
            ]
        )

        with patch.object(self.agent, "structured_llm", criteria_parser), patch.object(
            self.agent, "search_properties", return_value=[source]
        ), patch.object(self.agent, "listing_details_llm", fact_parser):
            result = self.agent.search_criteria_agent(state)

        self.assertEqual(len(result["property_results"]), 1)
        self.assertEqual(
            result["property_results"][0]["verification_status"], "verified"
        )
        self.assertEqual(result["property_results"][0]["details"]["price"], "₹70 Lakhs")

    def test_nesapakkam_2_to_3_bhk_search_keeps_unknowns_but_rejects_proven_violations(self):
        from langchain_core.messages import AIMessage

        request = "Find 2-3 BHK houses for sale in Nesapakkam, Chennai under 80 lakhs"
        state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {"request": request},
                            "id": "nesapakkam-range",
                        }
                    ],
                )
            ]
        }
        parser = Mock()
        parser.invoke.return_value = self.agent.SearchCriteriaObject(
            locality="Nesapakkam",
            localities=["Nesapakkam"],
            city="Chennai",
            transaction_type="sale",
            min_bedroom=2,
            max_bedroom=3,
            max_price=8_000_000,
        )
        candidate_texts = [
            "2 BHK independent house for sale in Nesapakkam, Chennai. Price ₹70 Lakhs.",
            "3 BHK independent house for sale in Nesapakkam, Chennai. Price not stated.",
            "Independent house for sale in Nesapakkam, Chennai. Price ₹70 Lakhs.",
            "3 BHK independent house for sale. Price ₹70 Lakhs.",
            "4 BHK independent house for sale in Nesapakkam, Chennai. Price ₹70 Lakhs.",
            "2 BHK independent house for sale in Nesapakkam, Chennai. Price ₹90 Lakhs.",
            "2 BHK independent house for sale in Porur, Chennai. Price ₹70 Lakhs.",
        ]
        listings = []
        facts = []
        for index, candidate_text in enumerate(candidate_texts):
            url = f"https://portal.example/property/nesapakkam-{index}"
            listings.append(
                {
                    "title": f"Independent house option {index}",
                    "url": url,
                    "content": candidate_text,
                    "raw_content": candidate_text,
                    "direct_extracted": True,
                    "retrieved_at": "2026-12-14T00:00:00+00:00",
                }
            )
            bhk = "4 BHK" if index == 4 else "2 BHK" if index in {0, 5, 6} else "3 BHK" if index in {1, 3} else ""
            location = "Porur, Chennai" if index == 6 else "Nesapakkam, Chennai" if index != 3 else ""
            price = "₹90 Lakhs" if index == 5 else "₹70 Lakhs" if index in {0, 2, 3, 4, 6} else ""
            field_values = {
                "bhk": bhk,
                "exact_location": location,
                "transaction_type": "sale",
                "price": price,
            }
            field_quotes = {
                "bhk": bhk,
                "exact_location": location,
                "transaction_type": "for sale",
                "price": price,
            }
            facts.append(
                self.agent.PropertyListingFacts(
                    source_index=index,
                    is_specific_listing=True,
                    page_type="individual_listing",
                    candidate_title=f"Independent house option {index}",
                    candidate_text=candidate_text,
                    **field_values,
                    field_evidence={
                        field: quote for field, quote in field_quotes.items() if quote
                    },
                )
            )
        fact_parser = Mock()
        fact_parser.invoke.return_value = self.agent.PropertyListingFactsResponse(
            listings=facts
        )

        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=listings
        ) as property_search, patch.object(
            self.agent, "listing_details_llm", fact_parser
        ), self.assertLogs("src.graph_nodes.search_criteria_agent", level="INFO") as captured_logs:
            result = self.agent.search_criteria_agent(state)

        properties = result["property_results"]
        used_criteria = property_search.call_args.args[1]
        self.assertEqual(used_criteria["locality"], "Nesapakkam")
        self.assertEqual(used_criteria["transaction_type"], "sale")
        self.assertEqual(used_criteria["min_bedroom"], 2)
        self.assertEqual(used_criteria["max_bedroom"], 3)
        self.assertEqual(used_criteria["max_price"], 8_000_000)
        self.assertEqual(
            [property["url"] for property in properties],
            [listings[index]["url"] for index in (0, 1, 2, 3)],
        )
        self.assertEqual(properties[0]["verification_status"], "verified")
        self.assertNotIn("price", properties[1]["details"])
        self.assertNotIn("bhk", properties[2]["details"])
        self.assertNotIn("exact_location", properties[3]["details"])
        self.assertTrue(
            all(property["verification_status"] == "unverified" for property in properties[1:])
        )
        self.assertTrue(
            any(
                "event=extracted" in line
                and '"bhk": "2 BHK"' in line
                and "source_evidence=" in line
                and "2 BHK" in line
                for line in captured_logs.output
            )
        )
        self.assertTrue(
            any("verification_status=unverified" in line for line in captured_logs.output)
        )
        self.assertTrue(
            any("rejection_reason=above_maximum_price" in line for line in captured_logs.output)
        )
        self.assertTrue(
            any("rejection_reason=bedroom_range_exceeded" in line for line in captured_logs.output)
        )
        self.assertTrue(
            any("rejection_reason=locality_mismatch" in line for line in captured_logs.output)
        )

    def test_bedroom_bounds_are_preserved_as_exact_minimum_or_range(self):
        examples = (
            ("Find exactly 2 BHK in Chennai", 2, 2),
            ("Find up to 2 BHK in Chennai", None, 2),
            ("Find 2-3 BHK in Chennai", 2, 3),
            ("Find at least 3 BHK in Chennai", 3, None),
        )
        for request, minimum, maximum in examples:
            state = {
                **self.state,
                "messages": [
                    self.state["messages"][0].copy(
                        update={
                            "tool_calls": [
                                {
                                    "name": "ToSearchAgent",
                                    "args": {"request": request},
                                    "id": "search-bedrooms",
                                }
                            ]
                        }
                    )
                ],
            }
            parser = Mock()
            parser.invoke.return_value = self.agent.SearchCriteriaObject(city="Chennai")
            with self.subTest(request=request), patch.object(
                self.agent, "structured_llm", parser
            ), patch.object(self.agent, "search_properties", return_value=[]) as search:
                self.agent.search_criteria_agent(state)
            criteria = search.call_args.args[1]
            self.assertEqual(criteria.get("min_bedroom"), minimum)
            self.assertEqual(criteria.get("max_bedroom"), maximum)

    def test_category_candidates_are_segmented_and_constraints_are_never_bypassed(self):
        from langchain_core.messages import AIMessage

        request = "Find exactly 2 BHK houses for sale in Nesapakkam under 80 lakhs"
        state = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {"request": request},
                            "id": "segmented-results",
                        }
                    ],
                )
            ]
        }
        parser = Mock()
        parser.invoke.return_value = self.agent.SearchCriteriaObject(
            locality="Nesapakkam",
            localities=["Nesapakkam"],
            city="Chennai",
            transaction_type="sale",
            max_price=8_000_000,
            min_bedroom=2,
        )
        page_blocks = [
            "2 BHK independent house for sale in Nesapakkam, Chennai. Price ₹70 Lakhs.",
            "2 BHK independent house for sale in Nesapakkam, Chennai. Price not stated.",
            "3 BHK independent house for sale in Nesapakkam, Chennai. Price ₹70 Lakhs.",
        ]
        source = {
            "title": "Properties for Sale Below 80 Lakhs in Nesapakkam",
            "url": "https://nobroker.in/search?locality=nesapakkam",
            "content": "\n".join(page_blocks),
            "raw_content": "\n".join(page_blocks),
            "direct_extracted": True,
            "retrieved_at": "2026-12-12T12:00:00+00:00",
        }
        facts = []
        for index, (block, bedrooms, price) in enumerate(
            ((page_blocks[0], "2 BHK", "₹70 Lakhs"),
             (page_blocks[1], "2 BHK", ""),
             (page_blocks[2], "3 BHK", "₹70 Lakhs"))
        ):
            evidence = {
                "exact_location": "Nesapakkam, Chennai",
                "bhk": bedrooms,
                "transaction_type": "for sale",
            }
            if price:
                evidence["price"] = price
            facts.append(
                self.agent.PropertyListingFacts(
                    source_index=0,
                    is_specific_listing=False,
                    page_type="category_page",
                    candidate_title=f"{bedrooms} house in Nesapakkam option {index + 1}",
                    candidate_text=block,
                    exact_location="Nesapakkam, Chennai",
                    bhk=bedrooms,
                    transaction_type="sale",
                    price=price,
                    field_evidence=evidence,
                )
            )
        fact_parser = Mock()
        fact_parser.invoke.return_value = self.agent.PropertyListingFactsResponse(
            listings=facts
        )
        resolution = {
            str(index): {
                "url": f"https://nobroker.in/property/house/{index + 1}",
                "title": item.candidate_title,
                "content": item.candidate_text,
            }
            for index, item in enumerate(facts)
        }
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=[source]
        ), patch.object(self.agent, "listing_details_llm", fact_parser), patch.object(
            self.agent,
            "resolve_individual_listing_urls",
            return_value=resolution,
        ):
            result = self.agent.search_criteria_agent(state)

        properties = result["property_results"]
        self.assertEqual(len(properties), 2)
        self.assertEqual(properties[0]["verification_status"], "verified")
        self.assertEqual(properties[0]["details"]["price"], "₹70 Lakhs")
        self.assertEqual(properties[1]["verification_status"], "unverified")
        self.assertNotIn("price", properties[1]["details"])
        self.assertEqual(properties[0]["url"], "https://nobroker.in/property/house/1")
        self.assertEqual(
            properties[0]["details"]["field_evidence"]["price"]["source_url"],
            source["url"],
        )
        self.assertIn("Candidates needing verification", result["messages"][-1].content)

    def test_returns_only_search_results_with_source_links(self):
        criteria = self.agent.SearchCriteriaObject(city="Chennai")
        parser = Mock()
        parser.invoke.return_value = criteria
        page_text = (
            "2 BHK independent house for sale in Chennai. Price ₹60 Lakhs."
        )
        listings = [
            {
                "title": "2 BHK Independent House for sale in Chennai",
                "content": page_text,
                "url": "https://listings.example/chennai",
                "retrieved_at": "2026-11-28T12:00:00+00:00",
                "raw_content": page_text,
                "direct_extracted": True,
            }
        ]
        facts = self.agent.PropertyListingFacts(
            source_index=0,
            is_specific_listing=True,
            candidate_title=listings[0]["title"],
            candidate_text=page_text,
            exact_location="Chennai",
            bhk="2 BHK",
            transaction_type="sale",
            price="₹60 Lakhs",
            field_evidence={
                "exact_location": "Chennai",
                "bhk": "2 BHK",
                "transaction_type": "for sale",
                "price": "₹60 Lakhs",
            },
        )
        property_parser = Mock()
        property_parser.invoke.return_value = self.agent.PropertyListingFactsResponse(
            listings=[facts]
        )
        state = {
            **self.state,
            "messages": [
                self.state["messages"][0].copy(
                    update={
                        "tool_calls": [
                            {
                                "name": "ToSearchAgent",
                                "args": {"request": "2 BHK house for sale in Chennai"},
                                "id": "search-chennai",
                            }
                        ]
                    }
                )
            ],
        }
        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=listings
        ), patch.object(self.agent, "listing_details_llm", property_parser):
            result = self.agent.search_criteria_agent(state)

        response = result["messages"][-1].content
        self.assertIn("https://listings.example/chennai", response)
        self.assertIn("confirm current price and availability", response)
        self.assertEqual(result["property_results"][0]["verification_status"], "verified")
        self.assertEqual(
            result["property_results"],
            [
                {
                    "title": listings[0]["title"],
                    "url": "https://listings.example/chennai",
                    "summary": page_text,
                    "retrieved_at": "2026-11-28T12:00:00+00:00",
                    "details": {
                        "exact_location": "Chennai",
                        "location_provenance": {
                            "status": "verified_address",
                            "locality": "",
                            "city": "Chennai",
                            "state": "",
                            "pincode": "",
                            "landmarks": [],
                            "evidence": [
                                {
                                    "component": "city",
                                    "value": "Chennai",
                                    "source_type": "listing_page",
                                    "source_url": "https://listings.example/chennai",
                                    "quote": "Chennai",
                                }
                            ],
                        },
                        "bhk": "2 BHK",
                        "transaction_type": "sale",
                        "price": "₹60 Lakhs",
                        "field_evidence": {
                            "exact_location": {
                                "source_url": "https://listings.example/chennai",
                                "quote": "Chennai",
                            },
                            "bhk": {
                                "source_url": "https://listings.example/chennai",
                                "quote": "2 BHK",
                            },
                            "transaction_type": {
                                "source_url": "https://listings.example/chennai",
                                "quote": "for sale",
                            },
                            "price": {
                                "source_url": "https://listings.example/chennai",
                                "quote": "₹60 Lakhs",
                            },
                        },
                        "source_coverage": "full",
                        "verification_status": "verified",
                        "verification_notes": [],
                    },
                    "verification_status": "verified",
                    "verification_notes": [],
                }
            ],
        )

    def test_returns_up_to_fifteen_genuine_individual_candidates(self):
        from langchain_core.messages import AIMessage

        criteria = self.agent.SearchCriteriaObject(city="Austin")
        parser = Mock()
        parser.invoke.return_value = criteria
        listings = []
        facts = []
        for index in range(18):
            url = f"https://listings.example/austin-home-{index}"
            text = f"2 BHK house in Austin for sale. Listing {index}."
            listings.append(
                {
                    "title": f"2 BHK house in Austin {index}",
                    "content": text,
                    "raw_content": text,
                    "url": url,
                    "retrieved_at": "2026-12-12T12:00:00+00:00",
                    "direct_extracted": True,
                }
            )
            facts.append(
                self.agent.PropertyListingFacts(
                    source_index=index,
                    is_specific_listing=True,
                    page_type="individual_listing",
                    candidate_title=f"2 BHK house in Austin {index}",
                    candidate_text=text,
                    exact_location="Austin",
                    bhk="2 BHK",
                    transaction_type="sale",
                    field_evidence={
                        "exact_location": "Austin",
                        "bhk": "2 BHK",
                        "transaction_type": "for sale",
                    },
                )
            )
        property_parser = Mock()
        property_parser.invoke.return_value = self.agent.PropertyListingFactsResponse(
            listings=facts
        )
        state = {
            **self.state,
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ToSearchAgent",
                            "args": {"request": "Homes in Austin"},
                            "id": "search-austin-candidates",
                        }
                    ],
                )
            ],
        }

        with patch.object(self.agent, "structured_llm", parser), patch.object(
            self.agent, "search_properties", return_value=listings
        ), patch.object(self.agent, "listing_details_llm", property_parser):
            result = self.agent.search_criteria_agent(state)

        returned = result["property_results"]
        self.assertEqual(len(returned), 15)
        self.assertEqual(len({item["url"] for item in returned}), 15)
        self.assertTrue(all(item["verification_status"] == "verified" for item in returned))
