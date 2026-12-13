import os
import logging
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


def _get_firebase_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    project_id = os.getenv("FIREBASE_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        raise FirebaseAuthConfigurationError(
            "FIREBASE_PROJECT_ID or GOOGLE_CLOUD_PROJECT is required."
        )

    try:
        app_credential = credentials.ApplicationDefault()
        return firebase_admin.initialize_app(
            app_credential,
            options={"projectId": project_id},
        )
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


def verify_firebase_id_token(id_token: str) -> Dict[str, Any]:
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
            "Firebase ID token rejected | reason=%s | error_type=%s | expected_project=%s",
            reason,
            type(error).__name__,
            expected_project or "unknown",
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
    message = str(error).casefold()
    if "audience" in message or "aud" in message:
        return "project_or_audience_mismatch"
    if "issuer" in message or "iss" in message:
        return "issuer_mismatch"
    return "invalid_signature_or_claims"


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
