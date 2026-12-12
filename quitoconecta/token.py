import argparse
from datetime import datetime, timedelta, timezone

import jwt

from .auth import signing_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera un JWT para una cuenta ficticia local")
    parser.add_argument("subject")
    args = parser.parse_args()
    if not args.subject.strip():
        parser.error("El identificador de usuario es obligatorio")
    print(jwt.encode({
        "sub": args.subject,
        "iss": "quitoconecta-local",
        "aud": "quitoconecta",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
    }, signing_key(), algorithm="HS256"))


if __name__ == "__main__":
    main()
