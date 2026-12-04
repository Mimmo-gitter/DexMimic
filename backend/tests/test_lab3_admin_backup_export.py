from typing import Any

from httpx import AsyncClient


async def test_admin_rbac_settings_audit_diagnostics_backups_and_export_import(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    op_h = actors["headers"]["operator"]
    res_h = actors["headers"]["researcher"]
    mnt_h = actors["headers"]["maintainer"]

    # Non-maintainers are strictly blocked from /api/v1/admin/*
    assert (await client.get("/api/v1/admin/settings", headers=op_h)).status_code == 403
    assert (await client.get("/api/v1/admin/settings", headers=res_h)).status_code == 403
    assert (await client.post("/api/v1/admin/backups", headers=res_h)).status_code == 403

    # Settings CRUD & audit trail
    settings_list = await client.get("/api/v1/admin/settings", headers=mnt_h)
    assert settings_list.status_code == 200
    assert len(settings_list.json()) >= 9

    upd = await client.patch(
        "/api/v1/admin/settings/replay_error_tolerance_deg",
        headers=mnt_h,
        json={"value": "12.5"},
    )
    assert upd.status_code == 200
    assert upd.json()["value"] == "12.5"

    bad_upd = await client.patch(
        "/api/v1/admin/settings/replay_error_tolerance_deg",
        headers=mnt_h,
        json={"value": "not-a-float"},
    )
    assert bad_upd.status_code == 422

    # Diagnostics (PostgreSQL + TimescaleDB hypertable chunks & table stats)
    diag = await client.get("/api/v1/admin/diagnostics", headers=mnt_h)
    assert diag.status_code == 200
    dbody = diag.json()
    assert dbody["timescaledb_version"] is not None
    assert dbody["hypertable_name"] == "telemetry_samples"
    assert len(dbody["tables"]) >= 18

    # Create backup, list, download, verify, dry-run restore, apply restore
    bkp = await client.post("/api/v1/admin/backups", headers=mnt_h)
    assert bkp.status_code == 201
    bid = bkp.json()["id"]
    assert len(bkp.json()["sha256_checksum"]) == 64

    b_list = await client.get("/api/v1/admin/backups", headers=mnt_h)
    assert b_list.status_code == 200
    assert len(b_list.json()) == 1

    dl = await client.get(f"/api/v1/admin/backups/{bid}/download", headers=mnt_h)
    assert dl.status_code == 200
    assert dl.headers["x-backup-sha256"] == bkp.json()["sha256_checksum"]

    ver = await client.post(f"/api/v1/admin/backups/{bid}/verify?lang=uk-UA", headers=mnt_h)
    assert ver.status_code == 200
    assert ver.json()["valid"] is True
    assert ver.json()["status"] == "verified"

    # Change tolerance, then restore from backup and verify value reverts to 12.5
    await client.patch(
        "/api/v1/admin/settings/replay_error_tolerance_deg",
        headers=mnt_h,
        json={"value": "9.0"},
    )
    dry_res = await client.post(
        f"/api/v1/admin/backups/{bid}/restore",
        headers=mnt_h,
        json={"dry_run": True},
    )
    assert dry_res.status_code == 200
    assert dry_res.json()["dry_run"] is True

    app_res = await client.post(
        f"/api/v1/admin/backups/{bid}/restore",
        headers=mnt_h,
        json={"dry_run": False},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "restored"

    restored_list = (await client.get("/api/v1/admin/settings", headers=mnt_h)).json()
    tol_item = next(x for x in restored_list if x["key"] == "replay_error_tolerance_deg")
    assert tol_item["value"] == "12.5"

    # Export JSON & CSV + Import dry-run & apply
    exp_json = await client.get(
        "/api/v1/admin/export?scope=settings&fmt=json",
        headers=mnt_h,
    )
    assert exp_json.status_code == 200
    assert "replay_error_tolerance_deg" in exp_json.text

    exp_csv = await client.get(
        "/api/v1/admin/export?scope=settings&fmt=csv",
        headers=mnt_h,
    )
    assert exp_csv.status_code == 200
    assert "key,value,value_type" in exp_csv.text

    imp_apply = await client.post(
        "/api/v1/admin/import",
        headers=mnt_h,
        json={
            "dry_run": False,
            "settings": {"drift_warning_pct": "6.5"},
            "gloves": [{"device_code": "GLOVE-IMP-01", "name": "Imported Glove"}],
            "hands": [
                {
                    "device_code": "HAND-IMP-01",
                    "name": "Imported Hand",
                    "servo_brand": "feetech",
                    "servo_model": "STS3215",
                }
            ],
        },
    )
    assert imp_apply.status_code == 200
    assert imp_apply.json()["settings_upserted"] == 1
    assert imp_apply.json()["gloves_created"] == 1
    assert imp_apply.json()["hands_created"] == 1

    # Audit logs recorded for all administrative operations
    logs = await client.get("/api/v1/admin/audit-logs", headers=mnt_h)
    assert logs.status_code == 200
    actions = {entry["action"] for entry in logs.json()}
    assert {
        "admin.setting_update",
        "admin.backup_create",
        "admin.backup_verify",
        "admin.backup_restore",
        "admin.data_export",
        "admin.data_import",
    }.issubset(actions)

    # Delete backup
    assert (await client.delete(f"/api/v1/admin/backups/{bid}", headers=mnt_h)).status_code == 204
