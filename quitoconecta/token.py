import argparse
from datetime import datetime, timedelta, timezone

import jwt

from .auth import signing_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera un JWT para una cuenta ficticia local")
    parser.add_argument("subject")
    parser.add_argument("--role", choices=("citizen", "admin"), default="citizen")
    parser.add_argument("--minutes", type=int, choices=range(1, 91), metavar="1-90", default=30)
    args = parser.parse_args()
    if not args.subject.strip():
        parser.error("El identificador de usuario es obligatorio")
    print(jwt.encode({
        "sub": args.subject,
        "role": args.role,
        "iss": "quitoconecta-local",
        "aud": "quitoconecta",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=args.minutes),
    }, signing_key(), algorithm="HS256"))


if __name__ == "__main__":
    main()
