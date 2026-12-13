import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.wishlist import (
    get_wishlist_items,
    remove_wishlist_item,
    router,
    save_wishlist_item,
)
from src.db import Base, get_wishlist_session
from src.util.firebase_auth import (
    FirebaseAuthConfigurationError,
    InvalidFirebaseToken,
    get_current_firebase_user,
)
from src.wishlist.schemas import WishlistItemCreate, WishlistItemResponse


class WishlistApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.user_a = {"uid": "firebase-user-a"}
        self.user_b = {"uid": "firebase-user-b"}

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    @staticmethod
    def property_payload(url="https://listings.example/home/42"):
        return WishlistItemCreate(
            title="Bright home near the park",
            url=url,
            summary="Three bedrooms and a garden.",
        )

    def test_add_list_and_remove_a_saved_home(self):
        response = Response(status_code=201)
        created = save_wishlist_item(
            self.property_payload(), response, self.user_a, self.session
        )

        self.assertEqual(response.status_code, 201)
        item = created["data"]
        self.assertEqual(item.title, "Bright home near the park")
        public_item = WishlistItemResponse.model_validate(item)
        self.assertNotIn("user_id", public_item.model_dump())

        listed = get_wishlist_items(100, 0, self.user_a, self.session)
        self.assertEqual([row.id for row in listed["data"]], [item.id])
        self.assertFalse(listed["meta"]["has_more"])

        removed = remove_wishlist_item(item.id, self.user_a, self.session)
        self.assertEqual(removed.status_code, 204)
        self.assertEqual(get_wishlist_items(100, 0, self.user_a, self.session)["data"], [])

    def test_duplicate_canonical_url_returns_existing_item(self):
        first = save_wishlist_item(
            self.property_payload("HTTPS://Listings.Example/home/42#photos"),
            Response(),
            self.user_a,
            self.session,
        )
        duplicate_response = Response()
        duplicate = save_wishlist_item(
            self.property_payload("https://listings.example/home/42"),
            duplicate_response,
            self.user_a,
            self.session,
        )

        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(duplicate["data"].id, first["data"].id)
        self.assertEqual(len(get_wishlist_items(100, 0, self.user_a, self.session)["data"]), 1)

    def test_wishlist_json_persists_optional_field_provenance_without_migration(self):
        item = WishlistItemCreate(
            title="Verified Chennai home",
            url="https://listings.example/home/43",
            summary="2 BHK house for sale.",
            details={
                "bhk": "2 BHK",
                "verification_status": "verified",
                "field_evidence": {
                    "bhk": {
                        "source_url": "https://listings.example/home/43",
                        "quote": "2 BHK",
                    }
                },
                "location_provenance": {
                    "status": "url_supported",
                    "locality": "Porur",
                    "city": "Chennai",
                    "state": "Tamil Nadu",
                    "pincode": "600116",
                    "landmarks": ["Everest badminton academy"],
                    "evidence": [
                        {
                            "component": "locality",
                            "value": "Porur",
                            "source_type": "url",
                            "source_url": "https://listings.example/home/43",
                            "quote": "/property/in-porur-chennai",
                        }
                    ],
                },
                "approx_distance_km": 3.2,
                "distance_attribution": "© OpenStreetMap contributors",
            },
        )

        saved = save_wishlist_item(item, Response(status_code=201), self.user_a, self.session)
        returned = WishlistItemResponse.model_validate(saved["data"])

        self.assertEqual(returned.details.verification_status, "verified")
        self.assertEqual(returned.details.field_evidence["bhk"].quote, "2 BHK")
        self.assertEqual(returned.details.location_provenance.status, "url_supported")
        self.assertEqual(returned.details.location_provenance.locality, "Porur")
        self.assertEqual(
            returned.details.location_provenance.evidence[0].source_type, "url"
        )
        self.assertEqual(returned.details.approx_distance_km, 3.2)
        self.assertEqual(returned.details.distance_attribution, "© OpenStreetMap contributors")

    def test_saved_homes_are_isolated_by_verified_user(self):
        created = save_wishlist_item(
            self.property_payload(), Response(status_code=201), self.user_a, self.session
        )
        item_id = created["data"].id

        self.assertEqual(get_wishlist_items(100, 0, self.user_b, self.session)["data"], [])
        with self.assertRaises(HTTPException) as error:
            remove_wishlist_item(item_id, self.user_b, self.session)
        self.assertEqual(error.exception.status_code, 404)

    def test_list_is_bounded_and_reports_more_results(self):
        for index in range(3):
            save_wishlist_item(
                WishlistItemCreate(
                    title=f"Home {index}",
                    url=f"https://listings.example/home/{index}",
                    summary="",
                ),
                Response(status_code=201),
                self.user_a,
                self.session,
            )

        page = get_wishlist_items(2, 0, self.user_a, self.session)

        self.assertEqual(len(page["data"]), 2)
        self.assertTrue(page["meta"]["has_more"])

    def test_rejects_missing_authentication(self):
        with self.assertRaises(HTTPException) as error:
            get_current_firebase_user(None)

        self.assertEqual(error.exception.status_code, 401)
        self.assertEqual(error.exception.headers["WWW-Authenticate"], "Bearer")

    def test_rejects_invalid_or_unverifiable_firebase_tokens(self):
        bearer = HTTPAuthorizationCredentials(scheme="Bearer", credentials="invalid")
        with patch(
            "src.util.firebase_auth.verify_firebase_id_token",
            side_effect=InvalidFirebaseToken("invalid"),
        ):
            with self.assertRaises(HTTPException) as error:
                get_current_firebase_user(bearer)
        self.assertEqual(error.exception.status_code, 401)

        with patch(
            "src.util.firebase_auth.verify_firebase_id_token",
            side_effect=FirebaseAuthConfigurationError("not configured"),
        ):
            with self.assertRaises(HTTPException) as error:
                get_current_firebase_user(
                    HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
                )
        self.assertEqual(error.exception.status_code, 503)

    def test_rejects_unsafe_urls_and_unexpected_fields(self):
        for payload in (
            {"title": "Unsafe", "url": "javascript:alert(1)", "summary": ""},
            {
                "title": "Credential URL",
                "url": "https://user:password@listings.example/home",
                "summary": "",
            },
            {
                "title": "Unexpected owner",
                "url": "https://listings.example/home",
                "summary": "",
                "user_id": "attacker",
            },
            {
                "title": "Unsafe provenance",
                "url": "https://listings.example/home",
                "summary": "",
                "details": {
                    "field_evidence": {
                        "bhk": {"source_url": "javascript:alert(1)", "quote": "2 BHK"}
                    }
                },
            },
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                WishlistItemCreate(**payload)

    def test_reports_database_as_unavailable_when_not_configured(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(HTTPException) as error:
                next(get_wishlist_session())

        self.assertEqual(error.exception.status_code, 503)

    def test_api_contract_exposes_resource_routes_and_status_codes(self):
        app = FastAPI()
        app.include_router(router)
        paths = app.openapi()["paths"]

        self.assertIn("get", paths["/api/v1/wishlist/items"])
        self.assertIn("post", paths["/api/v1/wishlist/items"])
        self.assertEqual(
            paths["/api/v1/wishlist/items"]["post"]["responses"].get("201")["description"],
            "Successful Response",
        )
        self.assertIn("delete", paths["/api/v1/wishlist/items/{item_id}"])


if __name__ == "__main__":
    unittest.main()
