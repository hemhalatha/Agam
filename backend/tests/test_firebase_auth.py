import unittest
from types import SimpleNamespace
from unittest.mock import patch

from firebase_admin import auth

from src.util.firebase_auth import (
    FirebaseAuthConfigurationError,
    InvalidFirebaseToken,
    _invalid_token_reason,
    verify_firebase_id_token,
)


class FirebaseTokenVerificationTests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(project_id="agam-2a424")
        self.app_patch = patch(
            "src.util.firebase_auth._get_firebase_app", return_value=self.app
        )
        self.verify_patch = patch("src.util.firebase_auth.auth.verify_id_token")
        self.app_patch.start()
        self.verify_token = self.verify_patch.start()

    def tearDown(self):
        self.verify_patch.stop()
        self.app_patch.stop()

    def test_expired_and_project_mismatched_tokens_remain_401(self):
        self.verify_token.side_effect = auth.ExpiredIdTokenError("expired", None)
        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("expired-token")

        self.verify_token.side_effect = auth.InvalidIdTokenError(
            "Firebase ID token has incorrect audience claim", None
        )
        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("wrong-project-token")
        self.assertEqual(
            _invalid_token_reason(
                auth.InvalidIdTokenError("incorrect audience claim", None)
            ),
            "project_or_audience_mismatch",
        )

    def test_firebase_admin_permission_failures_are_503_not_invalid_token_401(self):
        self.verify_token.side_effect = auth.InsufficientPermissionError(
            "permission denied", None, None
        )
        with self.assertRaises(FirebaseAuthConfigurationError):
            verify_firebase_id_token("valid-shaped-token")

    def test_certificate_service_failure_is_503(self):
        self.verify_token.side_effect = auth.CertificateFetchError(
            "certificate service unavailable", None
        )
        with self.assertRaises(FirebaseAuthConfigurationError):
            verify_firebase_id_token("valid-shaped-token")


if __name__ == "__main__":
    unittest.main()
