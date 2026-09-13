import logging
import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.settings import settings

logger = logging.getLogger(__name__)

api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="کلید احراز هویت API در هدر X-API-Key",
)

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="کلید احراز هویت API در هدر Authorization با فرمت Bearer <token>",
)


def verify_api_key(
    header_key: str | None = Security(api_key_header),
    bearer_creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> str:
    """Validate incoming requests against configured API keys.

    Supports either 'X-API-Key: <key>' or 'Authorization: Bearer <key>'.
    Uses constant-time comparison (secrets.compare_digest) to prevent timing attacks.
    """
    if not settings.auth_enabled:
        return "auth_disabled"

    valid_keys = settings.get_valid_api_keys()
    if not valid_keys:
        logger.error("API authentication is enabled, but no valid API keys are configured.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="API authentication misconfigured on server",
        )

    provided_key: str | None = None
    if header_key and header_key.strip():
        provided_key = header_key.strip()
    elif bearer_creds and bearer_creds.credentials and bearer_creds.credentials.strip():
        provided_key = bearer_creds.credentials.strip()

    if not provided_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid API key via 'X-API-Key' header or 'Authorization: Bearer <key>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    is_valid = any(
        secrets.compare_digest(provided_key, valid_key)
        for valid_key in valid_keys
    )

    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return provided_key
