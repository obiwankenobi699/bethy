"""Characterisation tests for site profile loading (bethy/config.py).

Pins the current validation behaviour of load_sites: a valid profile loads,
HTTPS is enforced for both URLs, site names must be identifiers, and a
missing file yields an empty mapping.
"""

import json

import pytest

from bethy.config import load_sites

PROFILE = {
    "login_url": "https://portal.example.edu/login",
    "username_selector": "#username",
    "password_selector": "#password",
    "submit_selector": "#submit",
    "attendance_url": "https://portal.example.edu/attendance",
    "attendance_selector": ".attendance",
}


def _write(tmp_path, data):
    path = tmp_path / "sites.json"
    path.write_text(json.dumps(data))
    return path


def test_valid_profile_loads(tmp_path):
    sites = load_sites(_write(tmp_path, {"college": PROFILE}))
    assert list(sites) == ["college"]
    assert sites["college"].login_url == PROFILE["login_url"]
    assert sites["college"].attendance_selector == ".attendance"


def test_missing_file_returns_empty(tmp_path):
    assert load_sites(tmp_path / "absent.json") == {}


def test_http_login_url_is_rejected(tmp_path):
    bad = dict(PROFILE, login_url="http://portal.example.edu/login")
    with pytest.raises(ValueError):
        load_sites(_write(tmp_path, {"college": bad}))


def test_http_attendance_url_is_rejected(tmp_path):
    bad = dict(PROFILE, attendance_url="http://portal.example.edu/attendance")
    with pytest.raises(ValueError):
        load_sites(_write(tmp_path, {"college": bad}))


def test_non_identifier_site_name_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_sites(_write(tmp_path, {"my college!": PROFILE}))


def test_non_object_profile_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_sites(_write(tmp_path, {"college": "not-a-profile"}))
