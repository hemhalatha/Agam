import os
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from src.util import geocoding


class GeocodingTests(unittest.TestCase):
    def setUp(self):
        with geocoding._cache_lock:
            geocoding._cache.clear()

    def test_resolves_only_locality_context_with_configured_user_agent(self):
        response = Mock()
        response.json.return_value = [
            {"lat": "13.04", "lon": "80.21", "display_name": "Nesapakkam"}
        ]
        with patch.dict(
            os.environ,
            {
                "GEOCODING_ENABLED": "true",
                "GEOCODING_BASE_URL": "https://geo.example/search",
                "GEOCODING_USER_AGENT": "Agam-test/1.0 (contact@example.test)",
            },
        ), patch.object(geocoding, "_nominatim_request_slot", return_value=nullcontext()), patch.object(
            geocoding.requests, "get", return_value=response
        ) as get:
            point = geocoding.geocode_locality("Nesapakkam", "Chennai", "Tamil Nadu")

        self.assertEqual(point, geocoding.GeoPoint(13.04, 80.21, "Nesapakkam"))
        self.assertEqual(get.call_args.kwargs["params"], {
            "q": "Nesapakkam, Chennai, Tamil Nadu",
            "format": "jsonv2",
            "limit": 1,
        })
        self.assertEqual(
            get.call_args.kwargs["headers"]["User-Agent"],
            "Agam-test/1.0 (contact@example.test)",
        )
        self.assertEqual(get.call_args.kwargs["timeout"], 8)

    def test_successful_lookup_is_cached(self):
        response = Mock()
        response.json.return_value = [{"lat": "13.04", "lon": "80.21"}]
        with patch.dict(os.environ, {"GEOCODING_ENABLED": "true"}), patch.object(
            geocoding, "_nominatim_request_slot", return_value=nullcontext()
        ), patch.object(geocoding.requests, "get", return_value=response) as get:
            first = geocoding.geocode_locality("Nesapakkam", "Chennai")
            second = geocoding.geocode_locality("Nesapakkam", "Chennai")

        self.assertEqual(first, second)
        get.assert_called_once()

    def test_timeout_is_handled_and_temporarily_negative_cached(self):
        with patch.dict(os.environ, {"GEOCODING_ENABLED": "true"}), patch.object(
            geocoding, "_nominatim_request_slot", return_value=nullcontext()
        ), patch.object(
            geocoding.requests, "get", side_effect=geocoding.requests.Timeout
        ) as get:
            first = geocoding.geocode_locality("Timeout Locality", "Chennai")
            second = geocoding.geocode_locality("Timeout Locality", "Chennai")

        self.assertIsNone(first)
        self.assertIsNone(second)
        get.assert_called_once()

    def test_disabled_or_unavailable_shared_limiter_never_calls_provider(self):
        with patch.dict(os.environ, {"GEOCODING_ENABLED": "false"}), patch.object(
            geocoding.requests, "get"
        ) as get:
            self.assertIsNone(geocoding.geocode_locality("Nesapakkam", "Chennai"))
        get.assert_not_called()

        with patch.dict(os.environ, {"GEOCODING_ENABLED": "true"}), patch(
            "src.db.get_engine", side_effect=RuntimeError("database unavailable")
        ), patch.object(geocoding.requests, "get") as get:
            self.assertIsNone(geocoding.geocode_locality("Velachery", "Chennai"))
        get.assert_not_called()

    def test_postgres_advisory_lock_is_held_for_a_full_second_after_request(self):
        connection = Mock()
        engine = Mock()
        engine.connect.return_value = connection
        with patch("src.db.get_engine", return_value=engine), patch.object(
            geocoding.time, "sleep"
        ) as sleep:
            with geocoding._nominatim_request_slot():
                pass

        self.assertEqual(connection.execute.call_count, 2)
        self.assertIn("pg_advisory_lock", str(connection.execute.call_args_list[0].args[0]))
        self.assertIn("pg_advisory_unlock", str(connection.execute.call_args_list[1].args[0]))
        sleep.assert_called_once_with(1.0)
        connection.close.assert_called_once()

    def test_distance_and_radius_configuration(self):
        first = geocoding.GeoPoint(13.0827, 80.2707, "Chennai")
        second = geocoding.GeoPoint(13.1278, 80.2089, "Nesapakkam")
        self.assertAlmostEqual(geocoding.distance_km(first, second), 8.36, delta=0.1)
        with patch.dict(os.environ, {"PROPERTY_SEARCH_NEAR_RADIUS_KM": "7.5"}):
            self.assertEqual(geocoding.near_radius_km(), 7.5)
        self.assertEqual(geocoding.DEFAULT_NEAR_RADIUS_KM, 5.0)


if __name__ == "__main__":
    unittest.main()
