from uuid import uuid4

import pytest
from pydantic import ValidationError

from quitoconecta.trips import Trip, trip_values
from quitoconecta.scheduler import Vapid
from cryptography.hazmat.primitives import serialization as enc
from cryptography.hazmat.primitives.asymmetric import ec


def sample():
    return dict(name="Casa", origin=uuid4(), destination=uuid4(), weekdays=[1, 3], departure="00:05")


@pytest.mark.parametrize("field,value", [
    ("departure", "24:10"), ("weekdays", []), ("weekdays", [8]),
    ("via", [{"lat": 120, "lon": 0}]), ("radius_m", -1),
    ("lead_minutes", 0), ("minimum_users", 4), ("categories", ["otro"])
])
def test_bad_trip(field, value):
    with pytest.raises(ValidationError):
        Trip(**(sample() | {field: value}))


def test_trip_serialization():
    data = sample()
    data["destination"] = data["origin"]
    with pytest.raises(ValidationError):
        Trip(**data)
    values = trip_values(Trip(**data, via=[{"lat": 0, "lon": -78}]))
    assert values["origin"] == str(data["origin"])
    assert values["active"] and not values["push"]


def test_vapid_key_format():
    private = ec.generate_private_key(ec.SECP256R1())
    pem = private.private_bytes(enc.Encoding.PEM, enc.PrivateFormat.PKCS8, enc.NoEncryption())
    assert Vapid.from_pem(pem)
