"""Who is calling: verifies the Supabase access token the web app sends with each request.

Supabase signs tokens with an asymmetric key and publishes the public half at a JWKS URL, so the
API checks signatures locally and needs no shared secret. Without SUPABASE_URL every protected
request is refused (503), never let through.
"""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"

_bearer = HTTPBearer(auto_error=False)


@lru_cache
def _jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    # Caches the keys; a token signed with an unseen key id triggers a refetch.
    return jwt.PyJWKClient(f"{supabase_url}/auth/v1/.well-known/jwks.json", cache_keys=True)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def verify_token(token: str, supabase_url: str) -> str:
    """Return the user id (`sub`) of a valid Supabase access token, or raise 401."""
    try:
        key = _jwks_client(supabase_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            issuer=f"{supabase_url}/auth/v1",
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWKClientConnectionError as err:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="Couldn't reach Supabase to check login"
        ) from err
    except jwt.PyJWTError as err:
        raise _unauthorized("Invalid or expired login") from err
    return claims["sub"]


def get_current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """FastAPI dependency: the signed-in user's id, from `Authorization: Bearer <token>`."""
    supabase_url = get_settings().supabase_url.rstrip("/")
    if not supabase_url:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="Login isn't configured (SUPABASE_URL)"
        )
    if credentials is None:
        raise _unauthorized("Sign in first")
    return verify_token(credentials.credentials, supabase_url)


UserDep = Annotated[str, Depends(get_current_user_id)]
