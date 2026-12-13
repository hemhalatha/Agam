import unittest
from types import SimpleNamespace
from unittest.mock import patch

from firebase_admin import auth
from google.auth import exceptions as google_auth_exceptions
from google.auth import jwt as google_jwt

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

    def test_future_issued_token_is_still_rejected_outside_tolerance(self):
        self.verify_token.side_effect = auth.InvalidIdTokenError(
            "Token used too early, 1000 < 1006",
            ValueError("Token used too early, 1000 < 1006"),
        )

        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("future-issued-token", source="websocket")

        self.verify_token.assert_called_once_with(
            "future-issued-token",
            app=self.app,
            check_revoked=True,
            clock_skew_seconds=5,
        )

    def test_valid_token_within_configured_clock_skew_is_accepted(self):
        claims = {"uid": "test-user", "aud": "agam-2a424"}
        self.verify_token.return_value = claims

        verified = verify_firebase_id_token("valid-token-with-small-clock-skew")

        self.assertEqual(verified, claims)
        self.verify_token.assert_called_once_with(
            "valid-token-with-small-clock-skew",
            app=self.app,
            check_revoked=True,
            clock_skew_seconds=5,
        )

        with patch("google.auth.jwt._helpers.datetime_to_secs", return_value=1_000):
            with self.assertRaises(google_auth_exceptions.InvalidValue):
                google_jwt._verify_iat_and_exp({"iat": 1_004, "exp": 2_000})
            google_jwt._verify_iat_and_exp(
                {"iat": 1_004, "exp": 2_000}, clock_skew_in_seconds=5
            )

    def test_expired_token_outside_clock_skew_remains_rejected(self):
        self.verify_token.side_effect = auth.ExpiredIdTokenError("expired", None)
        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("expired-token")

        self.verify_token.assert_called_once_with(
            "expired-token",
            app=self.app,
            check_revoked=True,
            clock_skew_seconds=5,
        )
        with patch("google.auth.jwt._helpers.datetime_to_secs", return_value=1_000):
            with self.assertRaises(google_auth_exceptions.InvalidValue):
                google_jwt._verify_iat_and_exp(
                    {"iat": 900, "exp": 994}, clock_skew_in_seconds=5
                )

    def test_wrong_audience_and_issuer_remain_rejected(self):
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
        self.verify_token.side_effect = auth.InvalidIdTokenError(
            "Firebase ID token has incorrect issuer claim", None
        )
        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("wrong-issuer-token")
        self.assertEqual(
            _invalid_token_reason(
                auth.InvalidIdTokenError("incorrect issuer claim", None)
            ),
            "issuer_mismatch",
        )

    def test_invalid_signature_and_custom_tokens_are_classified_without_logging_tokens(self):
        signature_error = auth.InvalidIdTokenError(
            "Signature verification failed", ValueError("Signature verification failed")
        )
        custom_token_error = auth.InvalidIdTokenError(
            "verify_id_token() expects an ID token, but was given a custom token.", None
        )

        self.assertEqual(_invalid_token_reason(signature_error), "invalid_signature")
        self.assertEqual(_invalid_token_reason(custom_token_error), "custom_token_received")

    def test_valid_id_token_uses_firebase_admin_signature_and_claim_verification(self):
        claims = {"uid": "test-user", "aud": "agam-2a424"}
        self.verify_token.return_value = claims

        verified = verify_firebase_id_token("valid-shaped-id-token")

        self.assertEqual(verified, claims)
        self.verify_token.assert_called_once_with(
            "valid-shaped-id-token",
            app=self.app,
            check_revoked=True,
            clock_skew_seconds=5,
        )

    def test_invalid_signature_remains_rejected(self):
        self.verify_token.side_effect = auth.InvalidIdTokenError(
            "Could not verify token signature.", ValueError("Could not verify token signature.")
        )

        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("invalid-signature-token")

        self.assertEqual(
            _invalid_token_reason(self.verify_token.side_effect), "invalid_signature"
        )

    def test_revoked_token_remains_rejected_with_revocation_check_enabled(self):
        self.verify_token.side_effect = auth.RevokedIdTokenError("revoked token")

        with self.assertRaises(InvalidFirebaseToken):
            verify_firebase_id_token("revoked-token")

        self.verify_token.assert_called_once_with(
            "revoked-token",
            app=self.app,
            check_revoked=True,
            clock_skew_seconds=5,
        )

    def test_existing_admin_app_for_another_project_is_rejected_as_configuration_error(self):
        self.app_patch.stop()
        credential = SimpleNamespace(get_credential=lambda: SimpleNamespace(project_id="other-project"))
        app = SimpleNamespace(project_id="agam-2a424", credential=credential)
        with patch("src.util.firebase_auth.firebase_admin.get_app", return_value=app), patch.dict(
            "os.environ", {"FIREBASE_PROJECT_ID": "agam-2a424"}
        ):
            from src.util.firebase_auth import _get_firebase_app

            with self.assertRaises(FirebaseAuthConfigurationError):
                _get_firebase_app()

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
