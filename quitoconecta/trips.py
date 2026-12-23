"""Owner-scoped trip API mounted on the authenticated gateway."""
from base64 import urlsafe_b64encode
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization as enc
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, HTTPException
from psycopg.errors import ForeignKeyViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, model_validator

from .accounts import ActiveIdentity, account_id
from .runtime import database

router = APIRouter(prefix="/v1", tags=["Viajes"])
Name = Annotated[str, Field(min_length=1, max_length=70, pattern=r"\S")]
Category = Literal["arbol_caido", "accidente", "cierre_vial"]


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Place(Point):
    name: Name


class Trip(BaseModel):
    name: Name
    origin: UUID
    destination: UUID
    via: list[Point] = Field(default_factory=list, max_length=100)
    weekdays: set[Annotated[int, Field(ge=1, le=7)]] = Field(min_length=1)
    departure: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    lead_minutes: int = Field(default=30, ge=1, le=180)
    radius_m: int = Field(default=250, ge=25, le=2000)
    minimum_users: int = Field(default=1, ge=1, le=3)
    categories: set[Category] = Field(default_factory=set)
    active: bool = True
    push: bool = False

    @model_validator(mode="after")
    def endpoints(self):
        if self.origin == self.destination and not self.via:
            raise ValueError("Falta un punto intermedio para el recorrido circular")
        return self


class Keys(BaseModel):
    auth: str = Field(pattern=r"^[\w-]{22}={0,2}$")
    p256dh: str = Field(pattern=r"^[\w-]{87}=?$")


class Device(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: Keys


def require(row):
    if not row:
        raise HTTPException(404, "Registro no encontrado")
    return row


@router.get("/places")
def places(identity: ActiveIdentity):
    with database() as db, db.cursor(row_factory=dict_row) as cur:
        return cur.execute("SELECT id,name,lat,lon FROM mobility.places WHERE owner_id=%s ORDER BY name,id",
                           (account_id(identity),)).fetchall()


@router.get("/trips")
def trips(identity: ActiveIdentity):
    with database() as db, db.cursor(row_factory=dict_row) as cur:
        return cur.execute("""
            SELECT id,name,origin,destination,via,weekdays,to_char(departure,'HH24:MI') AS departure,
                   lead_minutes,radius_m,minimum_users,categories,active,push
            FROM mobility.trips WHERE owner_id=%s ORDER BY departure,name
        """, (account_id(identity),)).fetchall()


def save(table, values, owner, key=None):
    # Only explicit model fields and internal table names enter SQL identifiers.
    fields = list(values)
    args = list(values.values())
    with database() as db:
        if key is None:
            key = uuid4()
            sql = f"INSERT INTO mobility.{table} ({','.join(fields)},id,owner_id) VALUES ({','.join(['%s']*len(args))},%s,%s)"
        else:
            assignments = ','.join(f"{field}=%s" for field in fields)
            sql = f"UPDATE mobility.{table} SET {assignments} WHERE id=%s AND owner_id=%s"
        try:
            require(db.execute(sql + " RETURNING id", (*args, key, owner)).fetchone())
        except ForeignKeyViolation as exc:
            raise HTTPException(422, "Elige lugares guardados en tu cuenta") from exc
    return {"id": key}


@router.post("/places", status_code=201)
def new_place(data: Place, identity: ActiveIdentity):
    return save("places", data.model_dump(), account_id(identity))


@router.put("/places/{key}")
def edit_place(key: UUID, data: Place, identity: ActiveIdentity):
    return save("places", data.model_dump(), account_id(identity), key)


def trip_values(data):
    values = data.model_dump(mode="json")
    values["via"] = Jsonb(values["via"])
    return values


@router.post("/trips", status_code=201)
def new_trip(data: Trip, identity: ActiveIdentity):
    return save("trips", trip_values(data), account_id(identity))


@router.put("/trips/{key}")
def edit_trip(key: UUID, data: Trip, identity: ActiveIdentity):
    return save("trips", trip_values(data), account_id(identity), key)


def remove(table, key, owner):
    with database() as db:
        try:
            require(db.execute(f"DELETE FROM mobility.{table} WHERE id=%s AND owner_id=%s RETURNING id",
                               (key, owner)).fetchone())
        except ForeignKeyViolation as exc:
            raise HTTPException(409, "Modifica primero los viajes que usan este lugar") from exc
    return {"deleted": True}


@router.delete("/places/{key}")
def delete_place(key: UUID, identity: ActiveIdentity):
    return remove("places", key, account_id(identity))


@router.delete("/trips/{key}")
def delete_trip(key: UUID, identity: ActiveIdentity):
    return remove("trips", key, account_id(identity))


@router.get("/trips/{key}/incidents")
def preview(key: UUID, identity: ActiveIdentity):
    with database() as db, db.cursor(row_factory=dict_row) as cur:
        require(cur.execute("SELECT id FROM mobility.trips WHERE id=%s AND owner_id=%s",
                            (key, account_id(identity))).fetchone())
        return cur.execute("""
            SELECT incident,category,users,lat,lon FROM mobility.affected
            WHERE trip=%s AND owner_id=%s ORDER BY incident LIMIT 100
        """, (key, account_id(identity))).fetchall()


@router.get("/push/key")
def public_key(identity: ActiveIdentity):
    account_id(identity)
    with database() as db:
        row = db.execute("SELECT public_key FROM mobility.keys").fetchone()
        if not row:
            key = ec.generate_private_key(ec.SECP256R1())
            public = key.public_key().public_bytes(enc.Encoding.X962, enc.PublicFormat.UncompressedPoint)
            private = key.private_bytes(enc.Encoding.PEM, enc.PrivateFormat.PKCS8, enc.NoEncryption())
            db.execute("INSERT INTO mobility.keys(pem,public_key) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                       (private, urlsafe_b64encode(public).decode().rstrip("=")))
            row = db.execute("SELECT public_key FROM mobility.keys").fetchone()
        return {"key": row[0]}


@router.post("/push/subscriptions")
def subscribe(data: Device, identity: ActiveIdentity):
    allowed = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
    url = urlsplit(data.endpoint)
    if url.scheme != "https" or url.netloc not in allowed or not url.path.startswith("/"):
        raise HTTPException(422, "Proveedor push no compatible")
    with database() as db:
        row = db.execute("""
            INSERT INTO mobility.devices AS d(id,owner_id,endpoint,keys) VALUES (%s,%s,%s,%s)
            ON CONFLICT(endpoint) DO UPDATE SET keys=excluded.keys
            WHERE d.owner_id=excluded.owner_id RETURNING id
        """, (uuid4(), account_id(identity), data.endpoint, Jsonb(data.keys.model_dump()))).fetchone()
        if not row:
            raise HTTPException(409, "Desactiva los avisos de la cuenta anterior en este navegador")
        return {"id": row[0]}


@router.delete("/push/subscriptions/{key}")
def unsubscribe(key: UUID, identity: ActiveIdentity):
    return remove("devices", key, account_id(identity))
