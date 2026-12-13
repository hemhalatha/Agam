import base64
import binascii
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict

import firebase_admin
from firebase_admin import auth, credentials, exceptions
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import DefaultCredentialsError

_bearer_auth = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


class FirebaseAuthConfigurationError(RuntimeError):
    """Raised when server-side Firebase credentials are missing or invalid."""


class InvalidFirebaseToken(ValueError):
    """Raised when a client Firebase ID token cannot be trusted."""


def _credential_project_id(app) -> str | None:
    try:
        credential = app.credential.get_credential()
    except DefaultCredentialsError as error:
        raise FirebaseAuthConfigurationError(
            "Firebase Admin Application Default Credentials are unavailable."
        ) from error
    return getattr(credential, "project_id", None)


def _get_firebase_app():
    expected_project_id = os.getenv("FIREBASE_PROJECT_ID") or os.getenv(
        "GOOGLE_CLOUD_PROJECT"
    )
    try:
        app = firebase_admin.get_app()
    except ValueError:
        app = None

    if app is not None:
        if (
            expected_project_id
            and app.project_id
            and app.project_id != expected_project_id
        ):
            raise FirebaseAuthConfigurationError(
                "The initialized Firebase Admin app uses a different project."
            )
        credential_project_id = _credential_project_id(app)
        if (
            expected_project_id
            and credential_project_id
            and credential_project_id != expected_project_id
        ):
            raise FirebaseAuthConfigurationError(
                "Firebase Admin credentials belong to a different project."
            )
        return app

    project_id = expected_project_id
    if not project_id:
        raise FirebaseAuthConfigurationError(
            "FIREBASE_PROJECT_ID or GOOGLE_CLOUD_PROJECT is required."
        )

    try:
        app_credential = credentials.ApplicationDefault()
        app = firebase_admin.initialize_app(
            app_credential,
            options={"projectId": project_id},
        )
        credential_project_id = _credential_project_id(app)
        if credential_project_id and credential_project_id != project_id:
            raise FirebaseAuthConfigurationError(
                "Firebase Admin credentials belong to a different project."
            )
        return app
    except DefaultCredentialsError as error:
        raise FirebaseAuthConfigurationError(
            "Firebase Admin Application Default Credentials are unavailable."
        ) from error
    except ValueError as error:
        try:
            return firebase_admin.get_app()
        except ValueError:
            raise FirebaseAuthConfigurationError(
                "Firebase Admin could not be initialized."
            ) from error


def verify_firebase_id_token(id_token: str, source: str = "rest") -> Dict[str, Any]:
    if not isinstance(id_token, str) or not id_token or len(id_token) > 16_384:
        raise InvalidFirebaseToken("Invalid ID token.")

    app = _get_firebase_app()
    try:
        decoded_token = auth.verify_id_token(id_token, app=app, check_revoked=True)
    except DefaultCredentialsError as error:
        # ApplicationDefault credentials are loaded lazily by Firebase Admin,
        # so missing ADC can surface here rather than during app initialization.
        raise FirebaseAuthConfigurationError(
            "Firebase Admin Application Default Credentials are unavailable."
        ) from error
    except auth.InvalidIdTokenError as error:
        reason = _invalid_token_reason(error)
        expected_project = getattr(app, "project_id", None)
        logger.warning(
            "Firebase ID token rejected | source=%s | reason=%s | error_type=%s | expected_project=%s",
            source if source in {"rest", "websocket"} else "unknown",
            reason,
            type(error).__name__,
            expected_project or "unknown",
        )
        if reason == "token_not_yet_valid":
            diagnostics = _token_time_diagnostics(id_token)
            sdk_iat_ahead = _sdk_iat_ahead_seconds(error)
            logger.warning(
                "Firebase token time diagnostic | source=%s | rejected_claim=iat | "
                "diagnostic_claims_unverified=true | backend_utc_now=%s | "
                "iat_minus_backend_seconds=%s | nbf_minus_backend_seconds=%s | "
                "exp_minus_backend_seconds=%s | sdk_iat_ahead_seconds=%s",
                source if source in {"rest", "websocket"} else "unknown",
                diagnostics.get("backend_utc_now", "unavailable"),
                diagnostics.get("iat_minus_backend_seconds", "unavailable"),
                diagnostics.get("nbf_minus_backend_seconds", "unavailable"),
                diagnostics.get("exp_minus_backend_seconds", "unavailable"),
                sdk_iat_ahead if sdk_iat_ahead is not None else "unavailable",
            )
        raise InvalidFirebaseToken("Firebase ID token verification failed.") from error
    except (auth.UserDisabledError, auth.UserNotFoundError) as error:
        reason = "user_disabled" if isinstance(error, auth.UserDisabledError) else "user_not_found"
        logger.warning("Firebase ID token rejected | reason=%s", reason)
        raise InvalidFirebaseToken("Firebase user is not available.") from error
    except (auth.CertificateFetchError, auth.InsufficientPermissionError) as error:
        logger.error(
            "Firebase Admin verification unavailable | error_type=%s",
            type(error).__name__,
        )
        raise FirebaseAuthConfigurationError(
            "Firebase Admin cannot complete token verification."
        ) from error
    except ValueError as error:
        raise InvalidFirebaseToken("Firebase ID token verification failed.") from error
    except exceptions.FirebaseError as error:
        logger.error(
            "Firebase Admin verification unavailable | error_type=%s",
            type(error).__name__,
        )
        raise FirebaseAuthConfigurationError(
            "Firebase Admin cannot complete token verification."
        ) from error

    uid = decoded_token.get("uid")
    if not isinstance(uid, str) or not uid:
        raise InvalidFirebaseToken("Firebase ID token has no user identifier.")
    return decoded_token


def _invalid_token_reason(error: Exception) -> str:
    if isinstance(error, auth.RevokedIdTokenError):
        return "revoked"
    if isinstance(error, auth.ExpiredIdTokenError):
        return "expired"
    message = " ".join(
        part
        for part in (str(error), str(getattr(error, "cause", "")))
        if part
    ).casefold()
    if "custom token" in message or "legacy custom" in message:
        return "custom_token_received"
    if "signature" in message:
        return "invalid_signature"
    if "audience" in message or "aud" in message:
        return "project_or_audience_mismatch"
    if "issuer" in message or "iss" in message:
        return "issuer_mismatch"
    if "used too early" in message or "issued in the future" in message:
        return "token_not_yet_valid"
    if "algorithm" in message or "alg" in message:
        return "invalid_algorithm"
    if "subject" in message or '"sub"' in message:
        return "invalid_subject_claim"
    if "kid" in message or "key id" in message:
        return "missing_signing_key_id"
    if "decode" in message or "malformed" in message or "format" in message:
        return "malformed_token"
    return "invalid_signature_or_claims"


def _token_time_diagnostics(
    id_token: str, now_epoch: float | None = None
) -> dict[str, str | float]:
    """Return time deltas only; decoded JWT claims are unverified diagnostics."""
    current_epoch = time.time() if now_epoch is None else now_epoch
    diagnostics: dict[str, str | float] = {
        "backend_utc_now": datetime.fromtimestamp(
            current_epoch, tz=timezone.utc
        ).isoformat(),
    }
    try:
        payload_segment = id_token.split(".")[1]
        payload_bytes = base64.urlsafe_b64decode(
            payload_segment + "=" * (-len(payload_segment) % 4)
        )
        payload = json.loads(payload_bytes)
    except (IndexError, ValueError, TypeError, binascii.Error):
        return diagnostics

    if not isinstance(payload, dict):
        return diagnostics

    for claim, output_name in (
        ("iat", "iat_minus_backend_seconds"),
        ("nbf", "nbf_minus_backend_seconds"),
        ("exp", "exp_minus_backend_seconds"),
    ):
        value = payload.get(claim)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            diagnostics[output_name] = round(float(value) - current_epoch, 3)
    return diagnostics


def _sdk_iat_ahead_seconds(error: Exception) -> float | None:
    """Extract the verifier's numeric `now < iat` delta without logging claims."""
    cause = str(getattr(error, "cause", ""))
    match = re.search(
        r"Token used too early,\s*(-?\d+(?:\.\d+)?)\s*<\s*(-?\d+(?:\.\d+)?)",
        cause,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    return round(float(match.group(2)) - float(match.group(1)), 3)


def get_current_firebase_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_auth),
) -> Dict[str, Any]:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return verify_firebase_id_token(credentials.credentials)
    except InvalidFirebaseToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The sign-in session is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except FirebaseAuthConfigurationError as error:
        logger.error(
            "Firebase authentication unavailable | error_type=%s",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from error
