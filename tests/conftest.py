"""Shared fixtures for the BETHY test suite.

The credential tests need a valid Fernet key in the environment before
any test exercises ``bethy.credentials.cipher()``, which loads settings
explicitly at call time via ``bethy.config.load_settings()``. Set it
here, at conftest import, before any test module imports bethy code.
"""

import os

from cryptography.fernet import Fernet

os.environ.setdefault("BETHY_SECRET_KEY", Fernet.generate_key().decode())

import pytest  # noqa: E402

from bethy.db import Store  # noqa: E402


@pytest.fixture()
def store(tmp_path) -> Store:
    return Store(tmp_path / "data")
