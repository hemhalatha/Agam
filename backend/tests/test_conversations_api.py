import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.conversations import router as conversations_router
from src.api.wishlist import router as wishlist_router
from src.conversations.models import Conversation
from src.conversations.repository import append_message, start_user_turn
from src.db import Base, get_database_session, get_wishlist_session
from src.util.firebase_auth import InvalidFirebaseToken


class ConversationApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.app = FastAPI()
        self.app.include_router(conversations_router)
        self.app.include_router(wishlist_router)

        def database_session():
            with Session(self.engine) as session:
                yield session

        self.app.dependency_overrides[get_database_session] = database_session
        self.app.dependency_overrides[get_wishlist_session] = database_session
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test"
        )

        def verify_token(token):
            if token == "token-user-a":
                return {"uid": "user-a"}
            if token == "token-user-b":
                return {"uid": "user-b"}
            raise InvalidFirebaseToken("invalid test token")

        self.auth_patch = patch(
            "src.util.firebase_auth.verify_firebase_id_token",
            side_effect=verify_token,
        )
        self.auth_patch.start()

    async def asyncTearDown(self):
        self.auth_patch.stop()
        await self.client.aclose()
        self.engine.dispose()

    @staticmethod
    def headers(token="token-user-a"):
        return {"Authorization": f"Bearer {token}"}

    async def test_missing_and_expired_auth_are_401(self):
        missing = await self.client.get("/api/v1/conversations")
        missing_wishlist_auth = await self.client.get("/api/v1/wishlist/items")
        expired = await self.client.get(
            "/api/v1/wishlist/items", headers=self.headers("expired-token")
        )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(missing_wishlist_auth.status_code, 401)
        self.assertEqual(expired.status_code, 401)

    async def test_create_then_retrieve_after_reload_preserves_history_json(self):
        created = await self.client.post(
            "/api/v1/conversations", headers=self.headers()
        )
        self.assertEqual(created.status_code, 201)
        conversation_id = created.json()["data"]["id"]

        with Session(self.engine) as session:
            conversation = session.get(Conversation, UUID(conversation_id))
            self.assertIsNotNone(conversation)
            context = start_user_turn(
                session, "user-a", UUID(conversation_id), "Find a home in Porur"
            )
            self.assertEqual(context["messages"], [])
            append_message(
                session,
                "user-a",
                UUID(conversation_id),
                "assistant",
                "One candidate.",
                properties=[
                    {
                        "title": "Home",
                        "details": {
                            "location_provenance": {
                                "status": "url_supported",
                                "locality": "Porur",
                                "evidence": [{"source_type": "url"}],
                            }
                        },
                    }
                ],
            )
            self.assertEqual(conversation.title, "Find a home in Porur")

        retrieved = await self.client.get(
            f"/api/v1/conversations/{conversation_id}", headers=self.headers()
        )
        self.assertEqual(retrieved.status_code, 200)
        messages = retrieved.json()["data"]["messages"]
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        property_details = messages[1]["properties"][0]["details"]
        self.assertEqual(property_details["location_provenance"]["locality"], "Porur")
        self.assertEqual(
            property_details["location_provenance"]["evidence"][0]["source_type"], "url"
        )

    async def test_missing_and_foreign_conversations_are_distinguished(self):
        missing_id = uuid4()
        missing = await self.client.get(
            f"/api/v1/conversations/{missing_id}", headers=self.headers()
        )
        created = await self.client.post(
            "/api/v1/conversations", headers=self.headers()
        )
        foreign_id = created.json()["data"]["id"]
        foreign = await self.client.get(
            f"/api/v1/conversations/{foreign_id}", headers=self.headers("token-user-b")
        )

        self.assertEqual(missing.status_code, 404)
        self.assertEqual(foreign.status_code, 403)
        with Session(self.engine) as session:
            self.assertEqual(session.query(Conversation).count(), 1)

    async def test_wishlist_authentication_remains_valid_across_requests(self):
        first = await self.client.get(
            "/api/v1/wishlist/items", headers=self.headers()
        )
        second = await self.client.get(
            "/api/v1/wishlist/items", headers=self.headers()
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["data"], second.json()["data"])

    async def test_message_turn_does_not_create_missing_conversation(self):
        from src.conversations.repository import ConversationNotFound, start_user_turn

        with Session(self.engine) as session:
            with self.assertRaises(ConversationNotFound):
                start_user_turn(session, "user-a", uuid4(), "hello")
        with Session(self.engine) as session:
            self.assertEqual(session.query(Conversation).count(), 0)


if __name__ == "__main__":
    unittest.main()
