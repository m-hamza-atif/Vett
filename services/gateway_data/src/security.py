import hashlib
import hmac
import os
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pydantic import BaseModel, Field, field_validator

EMAIL = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=256, repr=False)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        clean = value.strip().casefold()
        if not EMAIL.fullmatch(clean):
            raise ValueError("Enter a valid email address")
        return clean


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = os.urandom(16) if salt is None else salt
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    salt = bytes.fromhex(stored.partition(":")[0]) if stored else bytes(16)
    candidate = password_hash(password, salt)
    return hmac.compare_digest(candidate, stored or "") and stored is not None


def jwt_secret() -> str:
    value = os.getenv("JWT_SECRET", "")
    if len(value.encode()) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 bytes")
    return value


def issue(user_id: UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iss": "vett-gateway", "aud": "vett-api", "iat": now,
         "exp": now + timedelta(hours=8)},
        jwt_secret(), algorithm="HS256",
    )


def identify(token: str) -> UUID:
    claims = jwt.decode(token, jwt_secret(), algorithms=["HS256"], issuer="vett-gateway",
                        audience="vett-api", options={"require": ["sub", "iat", "exp"]})
    return UUID(claims["sub"])
