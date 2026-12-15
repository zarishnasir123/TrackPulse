from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

import jwt
from django.conf import settings
from django.views.decorators.debug import sensitive_variables


ALGORITHM = "HS256"
MAX_TOKEN_LENGTH = 4096


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    session_id: UUID
    token_id: UUID


@dataclass(frozen=True)
class TokenPair:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_in: int
    refresh_expires_at: datetime


def _encode(session, token_id, token_type, issued_at, expires_at):
    return jwt.encode(
        {
            "iss": settings.TRACKPULSE_JWT_ISSUER,
            "aud": settings.TRACKPULSE_JWT_AUDIENCE,
            "sub": str(session.user_id),
            "sid": str(session.pk),
            "jti": str(token_id),
            "token_type": token_type,
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        },
        settings.TRACKPULSE_JWT_SIGNING_KEY,
        algorithm=ALGORITHM,
    )


def issue_token_pair(session, refresh_token, now):
    access_expires_at = min(
        now + settings.TRACKPULSE_ACCESS_TOKEN_LIFETIME, session.expires_at
    )
    return TokenPair(
        access_token=_encode(session, uuid4(), "access", now, access_expires_at),
        refresh_token=_encode(
            session, refresh_token.pk, "refresh", now, refresh_token.expires_at
        ),
        expires_in=int(access_expires_at.timestamp()) - int(now.timestamp()),
        refresh_expires_at=refresh_token.expires_at,
    )


@sensitive_variables("token")
def decode_token(token, expected_type):
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    try:
        claims = jwt.decode(
            token,
            settings.TRACKPULSE_JWT_SIGNING_KEY,
            algorithms=[ALGORITHM],
            issuer=settings.TRACKPULSE_JWT_ISSUER,
            audience=settings.TRACKPULSE_JWT_AUDIENCE,
            options={
                "require": ["iss", "aud", "sub", "sid", "jti", "token_type", "iat", "exp"],
                "strict_aud": True,
            },
        )
        if claims["token_type"] != expected_type or any(
            type(claims[name]) is not int for name in ("iat", "exp")
        ):
            return None
        user_id = int(claims["sub"])
        if not 0 < user_id < 2**63 or str(user_id) != claims["sub"]:
            return None
        if claims["exp"] <= claims["iat"]:
            return None
        return TokenClaims(user_id, UUID(claims["sid"]), UUID(claims["jti"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError, OverflowError):
        return None
