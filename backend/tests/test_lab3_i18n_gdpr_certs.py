from typing import Any

from httpx import AsyncClient


async def test_i18n_gdpr_and_x509_certificates(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    op_h = actors["headers"]["operator"]
    mnt_h = actors["headers"]["maintainer"]

    # 1. Localization & Internationalization
    loc_uk = await client.get(
        "/api/v1/i18n/locale?lang=uk-UA&tz=Europe/Kyiv&units=metric&rtl_probe=ar",
        headers=op_h,
    )
    assert loc_uk.status_code == 200
    ubody = loc_uk.json()
    assert ubody["metadata"]["locale"] == "uk-UA"
    assert ubody["metadata"]["charset"] == "UTF-8"
    assert ubody["metadata"]["text_direction"] == "ltr"
    assert ubody["rtl_preview_direction"] == "rtl"
    assert ubody["sample_hardware_specs"][0]["converted_unit"] == "mm"

    loc_en = await client.get(
        "/api/v1/i18n/locale?lang=en-US&tz=America/New_York&units=imperial",
        headers=op_h,
    )
    assert loc_en.status_code == 200
    ebody = loc_en.json()
    assert ebody["metadata"]["locale"] == "en-US"
    assert ebody["sample_hardware_specs"][0]["converted_unit"] == "in"

    pref = await client.patch(
        "/api/v1/i18n/preferences",
        headers=op_h,
        json={
            "preferred_locale": "en-US",
            "preferred_timezone": "UTC",
            "preferred_unit_system": "imperial",
        },
    )
    assert pref.status_code == 200
    assert pref.json()["preferred_locale"] == "en-US"

    sort_res = await client.post(
        "/api/v1/i18n/sort-preview",
        headers=op_h,
        json={"locale": "uk-UA", "items": ["Їжак", "Ґанок", "Гора", "Єнот", "Еней"]},
    )
    assert sort_res.status_code == 200
    assert sort_res.json()["sorted_items"] == ["Гора", "Ґанок", "Еней", "Єнот", "Їжак"]

    # 2. GDPR Consent, Portability Export, and Art. 17 Anonymization
    consent = await client.post(
        "/api/v1/gdpr/consent",
        headers=op_h,
        json={"granted": True, "policy_version": "1.0"},
    )
    assert consent.status_code == 201
    assert consent.json()["request_type"] == "consent_grant"

    my_data = await client.get("/api/v1/gdpr/my-data", headers=op_h)
    assert my_data.status_code == 200
    assert my_data.json()["subject"]["email"] == "op@dexmimic.io"

    # Anonymize operator via Art. 17 self-erasure; verify subsequent login fails
    erased = await client.post("/api/v1/gdpr/erase-me", headers=op_h)
    assert erased.status_code == 200
    assert erased.json()["anonymized_email"].endswith("@anonymized.local")

    blocked_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "op@dexmimic.io", "password": "OpPass123!"},
    )
    assert blocked_login.status_code == 401

    # 3. X.509 PKI Certificate Issue, Verify, Rotate, Revoke & Signed CRL
    issued = await client.post(
        "/api/v1/admin/certificates/issue",
        headers=mnt_h,
        json={
            "common_name": "GLOVE-XIAO-99.dexmimic.local",
            "cert_type": "edge_device",
            "device_code": "GLOVE-XIAO-99",
            "valid_days": 180,
        },
    )
    assert issued.status_code == 201
    cert_id = issued.json()["certificate"]["id"]
    assert "BEGIN CERTIFICATE" in issued.json()["certificate"]["pem_certificate"]
    assert "BEGIN PRIVATE KEY" in issued.json()["private_key_pem"]

    verified = await client.get(f"/api/v1/admin/certificates/{cert_id}/verify", headers=mnt_h)
    assert verified.status_code == 200
    assert verified.json()["overall_valid"] is True
    assert verified.json()["signature_valid"] is True

    rotated = await client.post(
        f"/api/v1/admin/certificates/{cert_id}/rotate",
        headers=mnt_h,
        json={"valid_days": 365},
    )
    assert rotated.status_code == 200
    new_cert_id = rotated.json()["certificate"]["id"]
    assert new_cert_id != cert_id

    revoked = await client.post(
        f"/api/v1/admin/certificates/{new_cert_id}/revoke",
        headers=mnt_h,
        json={"reason": "device_decommissioned"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    ver_after_revoke = await client.get(
        f"/api/v1/admin/certificates/{new_cert_id}/verify", headers=mnt_h
    )
    assert ver_after_revoke.json()["overall_valid"] is False
    assert ver_after_revoke.json()["not_revoked"] is False

    crl = await client.get("/api/v1/admin/certificates/crl", headers=mnt_h)
    assert crl.status_code == 200
    assert "BEGIN X509 CRL" in crl.text
