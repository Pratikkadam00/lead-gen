from __future__ import annotations

import pytest

from app.core.security_guard import SecurityGuard


def test_disabled_connector_is_blocked(temp_db):
    guard = SecurityGuard(conn=temp_db)

    with pytest.raises(PermissionError):
        guard.assert_source_allowed("google_maps_placeholder", confirmed=True)


def test_external_source_requires_confirmation(temp_db):
    guard = SecurityGuard(conn=temp_db)

    with pytest.raises(PermissionError):
        guard.assert_source_allowed("manual_website_list", confirmed=False)


def test_login_like_url_is_blocked(temp_db):
    guard = SecurityGuard(conn=temp_db)

    with pytest.raises(PermissionError):
        guard.normalize_public_url("https://example.com/login")


def test_personal_linkedin_profiles_are_removed(temp_db):
    guard = SecurityGuard(conn=temp_db)

    clean = guard.sanitize_social_links(
        {
            "linkedin_person": "https://linkedin.com/in/private-person",
            "linkedin_company": "https://linkedin.com/company/example",
        }
    )

    assert "linkedin_person" not in clean
    assert "linkedin_company" in clean

