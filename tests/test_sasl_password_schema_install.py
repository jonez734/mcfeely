"""The SASL-password table is shipped and installed by Postoffice startup."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from bbsengine6.backend import objects

from postoffice import __main__ as postoffice_main

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "src" / "postoffice" / "sql" / "sasl_password.sql"
MANIFEST_FILE = ROOT / "src" / "postoffice" / "sql" / "objects.json"
STARTUP_FILE = ROOT / "src" / "postoffice" / "startup.py"


def test_sasl_password_table_migration_is_idempotent_and_linked_to_member():
    sql = SQL_FILE.read_text(encoding="utf-8").lower()
    assert "create table if not exists postoffice.sasl_password" in sql
    assert "member_moniker citext primary key" in sql
    assert "crypt_hash text not null" in sql
    assert "references engine.__member(moniker)" in sql
    assert "create index if not exists idx_sasl_password_enabled" in sql


def test_startup_imports_sasl_password_migration_and_manifest_tracks_table():
    startup = STARTUP_FILE.read_text(encoding="utf-8")
    assert '("postoffice.sasl_password", "sasl_password.sql")' in startup

    manifest = objects.load_manifest(json.loads(MANIFEST_FILE.read_text(encoding="utf-8")))
    assert any(
        obj.kind == "table" and obj.name == "postoffice.sasl_password"
        for obj in manifest.objects
    )


def test_install_flag_runs_startup_and_exits_before_menu():
    parsed = postoffice_main._build_parser().parse_args(["--install"])
    assert parsed.install is True

    with patch("bbsengine6.module.runmodule", return_value=True) as run_startup, patch(
        "postoffice.__main__.handle_menu"
    ) as run_menu, patch("postoffice.__main__.echo"):
        result = postoffice_main.main(None, argv=["--install"])

    assert result is True
    run_startup.assert_called_once()
    assert run_startup.call_args.args[1] == "startup"
    run_menu.assert_not_called()
