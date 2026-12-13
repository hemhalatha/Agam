import importlib
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from src.conversations.models import Conversation
from src.db import Base
from src.util.firebase_auth import InvalidFirebaseToken


class FakeWebSocket:
    def __init__(self, token="valid-token", messages=None):
        self.headers = {"origin": "http://localhost:5173"}
        self.token = token
        self.messages = messages or []
        self.accepted = False
        self.sent = []
        self.closed = None

    async def accept(self):
        self.accepted = True

    async def receive_json(self):
        return {"type": "auth", "idToken": self.token}

    async def send_json(self, value):
        self.sent.append(value)

    async def close(self, code, reason):
        self.closed = (code, reason)

    async def iter_json(self):
        for message in self.messages:
            yield message
        raise WebSocketDisconnect(code=1000)


class WebChatLifecycleTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("app-retell.server")

    async def asyncSetUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.conversation_id = uuid4()
        with Session(self.engine) as session:
            session.add(
                Conversation(
                    id=self.conversation_id,
                    user_id="user-a",
                    title="Existing chat",
                    search_criteria={},
                )
            )
            session.commit()

        async def run_inline(func, *args, **kwargs):
            return func(*args, **kwargs)

        self.process_message = AsyncMock()
        self.patches = [
            patch.object(self.server, "get_engine", return_value=self.engine),
            patch.object(self.server, "run_in_threadpool", side_effect=run_inline),
            patch.object(
                self.server,
                "verify_firebase_id_token",
                return_value={"uid": "user-a"},
            ),
            patch.object(self.server, "process_message", new=self.process_message),
        ]
        for item in self.patches:
            item.start()

    async def asyncTearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.engine.dispose()

    async def test_websocket_reconnect_authenticates_same_persisted_conversation(self):
        for _ in range(2):
            socket = FakeWebSocket(messages=[{"content": "Continue my search"}])
            await self.server.websocket_endpoint(
                socket, "agam", str(self.conversation_id), graph=None
            )
            self.assertTrue(socket.accepted)
            self.assertEqual(socket.sent, [{"type": "authenticated"}])
            self.assertIsNone(socket.closed)

        with Session(self.engine) as session:
            self.assertIsNotNone(session.get(Conversation, self.conversation_id))
        self.assertEqual(self.process_message.await_count, 2)
        self.assertEqual(
            [call.args for call in self.server.verify_firebase_id_token.call_args_list],
            [("valid-token", "websocket"), ("valid-token", "websocket")],
        )

    async def test_websocket_rejects_missing_conversation_before_auth_ack(self):
        socket = FakeWebSocket()
        await self.server.websocket_endpoint(socket, "agam", str(uuid4()), graph=None)

        self.assertEqual(socket.closed[0], 4404)
        self.assertEqual(socket.sent, [])

    async def test_websocket_rejects_conversation_owned_by_another_user(self):
        self.server.verify_firebase_id_token.return_value = {"uid": "user-b"}
        socket = FakeWebSocket()
        await self.server.websocket_endpoint(
            socket, "agam", str(self.conversation_id), graph=None
        )

        self.assertEqual(socket.closed[0], 4403)
        self.assertEqual(socket.sent, [])

    async def test_websocket_rejects_expired_token(self):
        self.server.verify_firebase_id_token.side_effect = InvalidFirebaseToken("expired")
        socket = FakeWebSocket(token="expired-token")
        await self.server.websocket_endpoint(
            socket, "agam", str(self.conversation_id), graph=None
        )

        self.assertEqual(socket.closed[0], 4401)
        self.assertEqual(socket.sent, [])


if __name__ == "__main__":
    unittest.main()
