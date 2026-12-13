import unittest
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.conversations.models import Conversation
from src.conversations.repository import append_message, get_conversation
from src.db import Base


class ConversationProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.conversation_id = uuid4()
        self.user_id = "test-user"
        self.session.add(
            Conversation(
                id=self.conversation_id,
                user_id=self.user_id,
                title="Search homes",
                search_criteria={},
            )
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_conversation_json_round_trips_property_provenance(self):
        properties = [
            {
                "title": "2 BHK home",
                "url": "https://listings.example/home/2",
                "summary": "2 BHK house for sale.",
                "verification_status": "verified",
                "details": {
                    "bhk": "2 BHK",
                    "field_evidence": {
                        "bhk": {
                            "source_url": "https://listings.example/home/2",
                            "quote": "2 BHK",
                        }
                    },
                    "location_provenance": {
                        "status": "url_supported",
                        "locality": "Porur",
                        "city": "Chennai",
                        "state": "",
                        "pincode": "",
                        "landmarks": ["Everest badminton academy"],
                        "evidence": [
                            {
                                "component": "locality",
                                "value": "Porur",
                                "source_type": "url",
                                "source_url": "https://listings.example/home/2",
                                "quote": "/in-porur-chennai",
                            }
                        ],
                    },
                },
            }
        ]

        append_message(
            self.session,
            self.user_id,
            self.conversation_id,
            "assistant",
            "Found one verified match.",
            properties=properties,
        )
        _, messages = get_conversation(
            self.session, self.user_id, self.conversation_id
        )

        self.assertEqual(messages[0].properties, properties)


if __name__ == "__main__":
    unittest.main()
