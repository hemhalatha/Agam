import os
from typing import Any, Dict

import firebase_admin
from firebase_admin import auth, credentials, exceptions
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import DefaultCredentialsError

_bearer_auth = HTTPBearer(auto_error=False)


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
    except (ValueError, exceptions.FirebaseError) as error:
        raise InvalidFirebaseToken("Firebase ID token verification failed.") from error

    uid = decoded_token.get("uid")
    if not isinstance(uid, str) or not uid:
        raise InvalidFirebaseToken("Firebase ID token has no user identifier.")
    return decoded_token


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
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from error
