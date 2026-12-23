import os
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


def signing_key() -> str:
    secret = os.environ.get("QC_JWT_SECRET", "")
    if len(secret.encode()) < 32:
        raise RuntimeError("Configura QC_JWT_SECRET con al menos 32 bytes")
    return secret


bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def decode_token(token: str) -> dict:
    claims = jwt.decode(
        token, signing_key(), algorithms=["HS256"],
        audience="quitoconecta", issuer="quitoconecta-local",
        options={"require": ["exp", "sub"]},
    )
    if not claims["sub"].strip():
        raise jwt.InvalidTokenError("Empty subject")
    return claims


@dataclass(frozen=True)
class Principal:
    subject: str
    token: str
    role: str


def verify(credentials: Credentials) -> Principal:
    if credentials is not None:
        try:
            claims = decode_token(credentials.credentials)
            return Principal(claims["sub"], credentials.credentials, claims.get("role", "citizen"))
        except jwt.InvalidTokenError:
            pass
    raise HTTPException(401, "Token ausente o inválido", headers={"WWW-Authenticate": "Bearer"})


Identity = Annotated[Principal, Depends(verify)]
