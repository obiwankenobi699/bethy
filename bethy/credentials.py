"""Store website logins locally, encrypted with a key kept outside SQLite."""

import argparse
import getpass
import sys

from cryptography.fernet import Fernet, InvalidToken

from bethy.config import Settings, load_settings, load_sites
from bethy.store import Store


class CredentialError(ValueError):
    """A credential problem the owner can fix, with an actionable cause.

    Raised instead of raw cryptography errors so transports and MCP
    tools can show the message directly: it always says what to do
    (usually: re-save the login) and never contains a key, a username
    or a password (B-12, B-29). Subclasses ValueError for backwards
    compatibility with callers that caught the old bare ValueError
    raised for a missing key.
    """


def cipher(settings: Settings | None = None) -> Fernet:
    settings = settings if settings is not None else load_settings()
    if not settings.secret_key:
        raise CredentialError("Set BETHY_SECRET_KEY in .env before storing credentials")
    try:
        return Fernet(settings.secret_key.encode())
    except (ValueError, TypeError):
        # Fernet reports a malformed key with a low-level message that
        # does not say where the key comes from or how to fix it.
        raise CredentialError(
            "BETHY_SECRET_KEY is not a valid Fernet key. Generate one with "
            "'bethy-credentials new-key' and set it in .env. Logins saved "
            "with a different key cannot be decrypted and must be re-saved."
        ) from None


def get_login(
    store: Store, site: str, settings: Settings | None = None
) -> tuple[str, str] | None:
    row = store.get_credentials(site)
    if row is None:
        return None
    encryption = cipher(settings)
    try:
        return tuple(encryption.decrypt(value).decode() for value in row)
    except (InvalidToken, UnicodeDecodeError):
        # Wrong/rotated key, or a corrupted row. The fix is always the
        # same and is safe to tell the owner; the raw cryptography
        # error is neither (B-12).
        raise CredentialError(
            f"The saved login for {site} could not be decrypted — the "
            "BETHY_SECRET_KEY may have changed or the stored login is "
            f"corrupted. Re-save it locally with: bethy-credentials set {site}"
        ) from None


def _warn_if_site_has_no_profile(settings: Settings, site: str) -> None:
    """Warn when *site* has no profile in the sites file (B-29).

    Saving a login for a typo'd site name used to succeed silently and
    only fail later, at attendance time, as 'no saved login' for the
    correct name. The save still goes ahead — a profile can be added
    afterwards — but never silently.
    """
    try:
        sites = load_sites(settings.sites_file)
    except Exception:
        print(
            f"Warning: could not read site profiles from {settings.sites_file}, "
            f"so '{site}' was not checked against them.",
            file=sys.stderr,
        )
        return
    if site not in sites:
        print(
            f"Warning: no site profile named '{site}' in {settings.sites_file}; "
            "this login will not be used until a profile with that exact "
            "name exists.",
            file=sys.stderr,
        )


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
    settings = load_settings()
    _warn_if_site_has_no_profile(settings, args.site)
    username = input("Username: ")
    password = getpass.getpass("Password: ")
    if not username.strip():
        parser.error("username must not be empty")
    if not password:
        parser.error("password must not be empty")
    encryption = cipher(settings)
    Store(settings.data_dir).save_credentials(
        args.site, encryption.encrypt(username.encode()), encryption.encrypt(password.encode())
    )
    print(f"Saved encrypted credentials for {args.site}")


if __name__ == "__main__":
    main()
