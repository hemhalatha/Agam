import base64
import json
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
    _sdk_iat_ahead_seconds,
    _token_time_diagnostics,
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

    @staticmethod
    def make_unsigned_test_token(payload):
        encode = lambda value: base64.urlsafe_b64encode(
            json.dumps(value).encode()
        ).decode().rstrip("=")
        return f"{encode({'alg': 'RS256', 'kid': 'test-key'})}.{encode(payload)}.test-signature"

    def test_future_iat_logs_safe_deltas_and_identifies_iat_not_nbf(self):
        now_epoch = 1_000.0
        token = self.make_unsigned_test_token(
            {"iat": 1_006, "nbf": 1_012, "exp": 2_000}
        )
        error = auth.InvalidIdTokenError(
            "Token used too early, 1000 < 1006",
            ValueError("Token used too early, 1000 < 1006"),
        )
        self.verify_token.side_effect = error

        with patch("src.util.firebase_auth.time.time", return_value=now_epoch):
            with self.assertLogs("src.util.firebase_auth", level="WARNING") as captured:
                with self.assertRaises(InvalidFirebaseToken):
                    verify_firebase_id_token(token, source="websocket")

        diagnostics = _token_time_diagnostics(token, now_epoch)
        self.assertEqual(diagnostics["iat_minus_backend_seconds"], 6.0)
        self.assertEqual(diagnostics["nbf_minus_backend_seconds"], 12.0)
        self.assertEqual(_sdk_iat_ahead_seconds(error), 6.0)
        self.assertEqual(_invalid_token_reason(error), "token_not_yet_valid")
        self.assertIn("rejected_claim=iat", captured.output[1])
        self.assertIn("iat_minus_backend_seconds=6.0", captured.output[1])
        self.assertIn("nbf_minus_backend_seconds=12.0", captured.output[1])
        self.assertNotIn(token, "\n".join(captured.output))

    def test_expired_timestamp_diagnostic_reports_seconds_past_expiry(self):
        token = self.make_unsigned_test_token({"iat": 900, "exp": 990})
        diagnostics = _token_time_diagnostics(token, now_epoch=1_000)

        self.assertEqual(diagnostics["exp_minus_backend_seconds"], -10.0)

    def test_google_jwt_verifier_supports_bounded_clock_skew_without_changing_app_default(self):
        claims_with_future_iat = {"iat": 1_003, "exp": 2_000}
        claims_with_near_expiry = {"iat": 900, "exp": 997}
        with patch("google.auth.jwt._helpers.datetime_to_secs", return_value=1_000):
            with self.assertRaises(google_auth_exceptions.InvalidValue):
                google_jwt._verify_iat_and_exp(claims_with_future_iat)
            google_jwt._verify_iat_and_exp(
                claims_with_future_iat, clock_skew_in_seconds=5
            )
            google_jwt._verify_iat_and_exp(
                claims_with_near_expiry, clock_skew_in_seconds=5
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
            "valid-shaped-id-token", app=self.app, check_revoked=True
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
