import os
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


def verify(credentials: Credentials) -> tuple[str, str]:
    if credentials is not None:
        try:
            claims = jwt.decode(
                credentials.credentials, signing_key(), algorithms=["HS256"],
                audience="quitoconecta", issuer="quitoconecta-local",
                options={"require": ["exp", "sub"]},
            )
            if claims["sub"].strip():
                return claims["sub"], credentials.credentials
        except jwt.InvalidTokenError:
            pass
    raise HTTPException(401, "Token ausente o inválido", headers={"WWW-Authenticate": "Bearer"})


Identity = Annotated[tuple[str, str], Depends(verify)]
