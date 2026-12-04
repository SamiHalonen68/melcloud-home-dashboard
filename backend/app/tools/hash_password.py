"""Creates the password hash and random keys for the env file.

    python -m app.tools.hash_password
"""
import getpass
import secrets

from app.core.security import hash_password


def main() -> None:
    pw = getpass.getpass("New app password: ")
    if len(pw) < 12:
        raise SystemExit("Use a password of at least 12 characters.")
    if pw != getpass.getpass("Again: "):
        raise SystemExit("The passwords do not match.")
    print("\nAdd these to /etc/lampo/lampo.env:\n")
    print(f"APP_PASSWORD_HASH={hash_password(pw)}")
    print(f"SECRET_KEY={secrets.token_urlsafe(48)}")
    print(f"NTFY_TOPIC=lampo-{secrets.token_urlsafe(24)}")


if __name__ == "__main__":
    main()
