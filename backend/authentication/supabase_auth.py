from uuid import UUID

import requests

from fastapi import Depends, HTTPException
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)

from backend.database.reader_connection import get_config


security = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):

    if not credentials:

        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    try:

        response = requests.get(
            get_config("SUPABASE_URL").rstrip("/") + "/auth/v1/user",
            headers={
                "apikey": get_config("SUPABASE_PUBLISHABLE_KEY"),
                "Authorization": f"Bearer {credentials.credentials}"
            },
            timeout=15,
            allow_redirects=False
        )

    except (requests.RequestException, RuntimeError):

        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable"
        ) from None

    if response.status_code in (400, 401, 403):

        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if response.status_code != 200:

        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable"
        )

    try:

        user = response.json()
        user_id = str(UUID(user["id"]))

    except (ValueError, KeyError, TypeError):

        raise HTTPException(
            status_code=401,
            detail="Invalid user identity"
        ) from None

    if user.get("role") != "authenticated":

        raise HTTPException(
            status_code=403,
            detail="Authenticated user required"
        )

    if not user.get("email_confirmed_at"):

        raise HTTPException(
            status_code=403,
            detail="Email verification required"
        )

    return {
        "user_id": user_id,
        "email": user.get("email"),
        "email_verified": True
    }
