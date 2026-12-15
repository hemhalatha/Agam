import unittest

from src.util.listing_location import extract_listing_location


class ListingLocationTests(unittest.TestCase):
    def test_nobroker_galaxy_homes_uses_listing_locality_not_landmark(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-porur-chennai/8aa9aab9a0f2176a01a0f250cfdf23e2/detail",
            "title": "2 BHK Flat In Galaxy Homes Porur For Sale In Porur",
            "content": "Galaxy Homes backside of Everest badminton academy. Nearby: Chitlapakkam.",
            "raw_content": "Galaxy Homes backside of Everest badminton academy. Nearby: Chitlapakkam.",
            "direct_extracted": True,
        }

        location = extract_listing_location(result, {}, {"city": "Chennai", "state": "Tamil Nadu"})

        self.assertEqual(location["status"], "url_supported")
        self.assertEqual(location["locality"], "Porur")
        self.assertEqual(location["city"], "Chennai")
        self.assertEqual(location["state"], "")
        self.assertIn("Everest badminton academy", location["landmarks"])
        self.assertIn("Chitlapakkam", location["landmarks"])

    def test_project_name_in_page_location_does_not_conflict_with_url_locality(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-porur-chennai/8aa9aab9a0f2176a01a0f250cfdf23e2/detail",
            "title": "2 BHK Flat In Galaxy Homes Porur For Sale In Porur",
            "content": "Galaxy Homes Porur is behind Everest badminton academy.",
        }
        details = {"exact_location": "Galaxy Homes Porur"}
        evidence = {"exact_location": {"quote": "Galaxy Homes Porur"}}

        location = extract_listing_location(
            result, details, {"city": "Chennai"}, evidence
        )

        self.assertEqual(location["status"], "verified_address")
        self.assertEqual(location["locality"], "Porur")

    def test_nobroker_chitlapakkam_url_supports_locality_and_pincode_metadata_wins(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-chitlapakkam-chennai/8a9f85c38dc44ad3018dc5586a2a2bfe/detail",
            "title": "2 BHK Flat For Sale In Chitlapakkam",
            "content": "Nearby: Chrompet Railway Station.",
            "raw_content": '<script type="application/ld+json">{"@type":"Apartment","address":{"@type":"PostalAddress","addressLocality":"Chitlapakkam","addressRegion":"Tamil Nadu","addressCountry":"India","postalCode":"600064","addressLocality":"Chitlapakkam"}}</script>',
            "direct_extracted": True,
        }

        location = extract_listing_location(result, {}, {"city": "Chennai"})

        self.assertEqual(location["status"], "verified_address")
        self.assertEqual(location["locality"], "Chitlapakkam")
        self.assertEqual(location["city"], "Chennai")
        self.assertEqual(location["state"], "Tamil Nadu")
        self.assertEqual(location["pincode"], "600064")

    def test_conflicting_listing_address_and_url_are_explicit(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/2-bhk-apartment-for-sale-in-porur-chennai/8aa9aab9a0f2176a01a0f250cfdf23e2/detail",
            "raw_content": '<script type="application/ld+json">{"address":{"addressLocality":"Chitlapakkam","addressRegion":"Tamil Nadu"}}</script>',
            "direct_extracted": True,
        }

        location = extract_listing_location(result, {}, {"city": "Chennai"})

        self.assertEqual(location["status"], "conflicting")
        self.assertEqual(location["locality"], "Chitlapakkam")

    def test_listing_address_is_not_conflicted_by_generic_locality_copy(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/home-in-porur-chennai/id/detail",
            "title": "2 BHK house at Porur, Chennai",
            "content": (
                "Located at Porur, Chennai. The project is situated in "
                "Nesapakkam, a popular residential area."
            ),
            "raw_content": (
                "Located at Porur, Chennai. The project is situated in "
                "Nesapakkam, a popular residential area."
            ),
            "direct_extracted": True,
        }
        details = {"exact_location": "Porur, Chennai"}
        evidence = {"exact_location": {"quote": "2 BHK house at Porur, Chennai"}}

        location = extract_listing_location(
            result, details, {"city": "Chennai"}, evidence
        )

        self.assertEqual(location["status"], "verified_address")
        self.assertEqual(location["locality"], "Porur")

    def test_location_text_near_landmark_does_not_become_property_locality(self):
        result = {
            "url": "https://www.nobroker.in/property/buy/listing/123/detail",
            "title": "2 BHK Apartment for sale",
            "content": "Located behind Galaxy Homes, near Chitlapakkam bus stop.",
            "direct_extracted": True,
        }

        location = extract_listing_location(result, {}, {"city": "Chennai"})

        self.assertEqual(location["status"], "missing")
        self.assertEqual(location["locality"], "")
        self.assertTrue(location["landmarks"])


if __name__ == "__main__":
    unittest.main()
