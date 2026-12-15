from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .auth import Identity, Principal, decode_token, signing_key
from .runtime import database

router = APIRouter(prefix="/v1")
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
dummy_hash = hasher.hash(uuid4().hex)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-z0-9_.-]{3,40}$")
    password: SecretStr = Field(min_length=12, max_length=128)


class Profile(BaseModel):
    display_name: str = Field(min_length=1, max_length=80, pattern=r"\S")


class Registration(Login, Profile):
    pass


def session_claims(token):
    try:
        claims = decode_token(token)
        if "jti" not in claims:
            return claims
        with database() as db:
            row = db.execute("""
                SELECT u.role FROM accounts.sessions s JOIN accounts.users u ON s.user_id=u.id
                WHERE s.id=%s AND u.id=%s AND s.expires_at>now()
            """, (UUID(claims["jti"]), UUID(claims["sub"]))).fetchone()
        if row and row[0] == claims.get("role"):
            return claims
    except (jwt.InvalidTokenError, ValueError, TypeError):
        pass
    raise HTTPException(401, "Sesión inválida o cerrada")


def active(identity: Identity) -> Principal:
    session_claims(identity.token)
    return identity


ActiveIdentity = Annotated[Principal, Depends(active)]


def account_id(identity):
    try:
        return UUID(identity.subject)
    except ValueError as error:
        raise HTTPException(404, "Este usuario no tiene perfil registrado") from error


@router.post("/auth/register", status_code=201)
def register(data: Registration):
    password_hash = hasher.hash(data.password.get_secret_value())
    with database() as db:
        row = db.execute("""
            INSERT INTO accounts.users (id,username,display_name,password_hash) VALUES (%s,%s,%s,%s)
            ON CONFLICT (username) DO NOTHING RETURNING id
        """, (uuid4(), data.username, data.display_name.strip(), password_hash)).fetchone()
        if row is None:
            raise HTTPException(409, "Nombre de usuario ocupado")
    return {"id": row[0], "username": data.username}


@router.post("/auth/login")
def login(data: Login, response: Response):
    with database() as db:
        row = db.execute("SELECT id,password_hash,role FROM accounts.users WHERE username=%s",
                         (data.username,)).fetchone()
        try:
            valid = hasher.verify(row[1] if row else dummy_hash, data.password.get_secret_value())
        except VerifyMismatchError:
            valid = False
        if not row or not valid:
            raise HTTPException(401, "Credenciales inválidas")
        user_id, _, role = row
        expiration = datetime.now(timezone.utc) + timedelta(minutes=30)
        session = uuid4()
        db.execute("DELETE FROM accounts.sessions WHERE expires_at<=now()")
        db.execute("INSERT INTO accounts.sessions VALUES (%s,%s,%s)", (session, user_id, expiration))
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": jwt.encode({
        "sub": str(user_id), "jti": str(session), "role": role, "exp": expiration,
        "iss": "quitoconecta-local", "aud": "quitoconecta",
    }, signing_key(), algorithm="HS256"), "token_type": "bearer", "role": role}


@router.post("/auth/logout", status_code=204)
def logout(identity: Identity):
    session = decode_token(identity.token).get("jti")
    if session:
        with database() as db:
            db.execute("DELETE FROM accounts.sessions WHERE id=%s AND user_id=%s",
                       (UUID(session), account_id(identity)))


@router.get("/me")
def me(identity: ActiveIdentity):
    with database() as db:
        row = db.execute("SELECT username,display_name,role FROM accounts.users WHERE id=%s",
                         (account_id(identity),)).fetchone()
    if not row:
        raise HTTPException(404, "Perfil no encontrado")
    return dict(zip(("username","display_name","role"), row))


@router.patch("/me")
def edit_profile(profile: Profile, identity: ActiveIdentity):
    with database() as db:
        db.execute("UPDATE accounts.users SET display_name=%s WHERE id=%s", (profile.display_name.strip(), account_id(identity)))
    return {"display_name": profile.display_name.strip()}
