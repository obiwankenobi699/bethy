"""Store website logins locally, encrypted with a key kept outside SQLite."""

import argparse
import getpass

from cryptography.fernet import Fernet

from bethy.config import Settings, load_settings
from bethy.db import Store


def cipher(settings: Settings | None = None) -> Fernet:
    settings = settings if settings is not None else load_settings()
    if not settings.secret_key:
        raise ValueError("Set BETHY_SECRET_KEY in .env before storing credentials")
    return Fernet(settings.secret_key.encode())


def get_login(
    store: Store, site: str, settings: Settings | None = None
) -> tuple[str, str] | None:
    row = store.get_credentials(site)
    if row is None:
        return None
    encryption = cipher(settings)
    return tuple(encryption.decrypt(value).decode() for value in row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage BETHY site credentials")
    parser.add_argument("command", choices=("new-key", "set"))
    parser.add_argument("site", nargs="?")
    args = parser.parse_args()
    if args.command == "new-key":
        print(Fernet.generate_key().decode())
        return
    if not args.site or not args.site.isidentifier():
        parser.error("site must be a simple name such as college")
    username = input("Username: ")
    password = getpass.getpass("Password: ")
    settings = load_settings()
    encryption = cipher(settings)
    Store(settings.data_dir).save_credentials(
        args.site, encryption.encrypt(username.encode()), encryption.encrypt(password.encode())
    )
    print(f"Saved encrypted credentials for {args.site}")


if __name__ == "__main__":
    main()
