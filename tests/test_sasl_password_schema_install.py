"""The SASL-password table is installed by explicit Postoffice install."""

from __future__ import annotations

import json
from argparse import Namespace
from importlib import resources
from pathlib import Path
from unittest.mock import MagicMock, patch

from bbsengine6.backend import objects
from bbsengine6 import module as bbsengine6_module
import pytest
from postoffice import __main__ as postoffice_main
from postoffice import install as postoffice_install
from postoffice import startup as postoffice_startup

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "src" / "postoffice" / "sql" / "sasl_password.sql"
MANIFEST_FILE = ROOT / "src" / "postoffice" / "sql" / "objects.json"
STARTUP_FILE = ROOT / "src" / "postoffice" / "startup.py"
GRANTS_FILE = ROOT / "src" / "postoffice" / "sql" / "cyrus_sasl_grants.sql"


def test_sasl_password_table_migration_is_idempotent_and_linked_to_member():
    sql = SQL_FILE.read_text(encoding="utf-8").lower()
    assert "create table if not exists postoffice.sasl_password" in sql
    assert "member_moniker citext primary key" in sql
    assert "crypt_hash text not null" in sql
    assert "references engine.__member(moniker)" in sql
    assert "create index if not exists idx_sasl_password_enabled" in sql


def test_install_imports_sasl_password_migration_and_manifest_tracks_table():
    install = STARTUP_FILE.read_text(encoding="utf-8")
    assert '("postoffice.sasl_password", "sasl_password.sql")' in install

    manifest = objects.load_manifest(json.loads(MANIFEST_FILE.read_text(encoding="utf-8")))
    assert any(
        obj.kind == "table" and obj.name == "postoffice.sasl_password"
        for obj in manifest.objects
    )


def test_cyrus_grants_sql_uses_configured_role_and_minimal_columns():
    packaged_sql = resources.files("postoffice.sql").joinpath(
        "cyrus_sasl_grants.sql"
    )
    assert packaged_sql.is_file()
    sql = GRANTS_FILE.read_text(encoding="utf-8").lower()
    assert "current_setting('postoffice.sasl_database_role', true)" in sql
    assert "grant connect on database %i to %i" in sql
    assert "grant usage on schema postoffice, engine to %i" in sql
    assert "revoke all privileges on table postoffice.sasl_password from %i" in sql
    assert "revoke all privileges on table engine.__member from %i" in sql
    assert "revoke all privileges on table engine.member, engine.member_flag, engine.map_member_flag from %i" in sql
    assert "grant select (member_moniker, crypt_hash, enabled)" in sql
    assert "grant select (moniker, accountexpires)" in sql
    assert "grant execute on function engine.member_is_approved(text) to %i" in sql
    assert "postoffice.cyrus_member_is_approved" not in sql
    assert "postoffice_obj" not in sql
    assert "postoffice_obj" not in sql
    assert "grant all" not in sql
    assert "grant select on postoffice.sasl_password to imapd" not in sql
    assert "revoke select on table postoffice.sasl_password from imapd" in sql


def test_installer_imports_packaged_cyrus_grants_sql():
    args = Namespace(debug=False)
    conn = object()
    events = []
    with patch(
        "postoffice.startup._set_sasl_database_role_setting",
        side_effect=lambda *args, **kwargs: events.append("set-role") or True,
    ), patch(
        "bbsengine6.database.importsql",
        side_effect=lambda *args, **kwargs: events.append("import-sql") or True,
    ) as importsql:
        assert postoffice_startup._apply_cyrus_sasl_grants(args, conn) is True

    assert events == ["set-role", "import-sql"]
    importsql.assert_called_once_with(
        args,
        "cyrus_sasl_grants.sql",
        conn=conn,
        package="postoffice",
    )


def test_installer_sets_role_setting_for_dynamic_sql_grants():
    conn = MagicMock()
    with patch(
        "postoffice.config.get_postoffice_sasl_database_role",
        return_value="cyrus_sasl",
    ):
        assert postoffice_startup._set_sasl_database_role_setting(conn) is True

    conn.cursor.return_value.__enter__.return_value.execute.assert_called_once_with(
        "SELECT set_config('postoffice.sasl_database_role', %s, true)",
        ("cyrus_sasl",),
    )


def test_install_and_startup_flags_are_available():
    assert postoffice_main._build_parser().parse_args(["--install"]).install is True
    assert postoffice_main._build_parser().parse_args(["--startup"]).startup is True
    with pytest.raises(SystemExit):
        postoffice_main._build_parser().parse_args(["--install", "--startup"])


@pytest.mark.parametrize(
    ("module_name", "package"),
    [("install", "postoffice"), ("startup", "postoffice"), ("postoffice", None)],
)
def test_postoffice_modules_match_bbsengine6_signature_contract(module_name, package):
    args = Namespace(debug=False)
    assert (
        bbsengine6_module.check(
            args, module_name, package=package, silent=False
        )
        is True
    )


def test_install_flag_runs_install_module_and_exits_before_menu():
    with patch("bbsengine6.module.run", return_value=True) as run_module, patch(
        "postoffice.__main__.handle_menu"
    ) as run_menu:
        result = postoffice_main.main(None, argv=["--install"])

    assert result is True
    run_module.assert_called_once()
    assert run_module.call_args.args[1] == "install"
    assert run_module.call_args.kwargs["package"] == "postoffice"
    run_menu.assert_not_called()


def test_startup_flag_runs_read_only_startup_module_and_exits_before_menu():
    with patch("bbsengine6.module.run", return_value=True) as run_module, patch(
        "postoffice.__main__.handle_menu"
    ) as run_menu:
        result = postoffice_main.main(None, argv=["--startup"])

    assert result is True
    run_module.assert_called_once()
    assert run_module.call_args.args[1] == "startup"
    assert run_module.call_args.kwargs["package"] == "postoffice"
    run_menu.assert_not_called()


def test_install_module_requires_superuser_before_role_check_or_ddl():
    events = []

    def reject_superuser(*args, **kwargs):
        events.append("superuser")
        return False

    with patch(
        "postoffice.install.checksuperuser.main", side_effect=reject_superuser
    ), patch(
        "postoffice.install._check_engine_account_expiry_column",
        side_effect=lambda *args, **kwargs: events.append("engine-schema") or True,
    ), patch(
        "postoffice.install._ensure_sasl_database_role",
        side_effect=lambda *args, **kwargs: events.append("role") or True,
    ), patch(
        "postoffice.install.startup.startup_main",
        side_effect=lambda *args, **kwargs: events.append("ddl") or True,
    ):
        assert postoffice_install.main(None, conn=object()) is False

    assert events == ["superuser"]


def test_install_module_checks_role_before_and_after_schema_ddl():
    events = []

    def record_superuser(*args, **kwargs):
        events.append("superuser")
        return True

    def record_role(*args, **kwargs):
        events.append("role")
        return True

    def record_install(*args, **kwargs):
        events.append("ddl")
        return True

    with patch(
        "postoffice.install.checksuperuser.main", side_effect=record_superuser
    ), patch(
        "postoffice.install._check_engine_account_expiry_column",
        side_effect=lambda *args, **kwargs: events.append("engine-schema") or True,
    ), patch(
        "postoffice.install._ensure_sasl_database_role", side_effect=record_role
    ), patch(
        "postoffice.install.startup.verify_startup", side_effect=record_role
    ), patch("postoffice.install.startup.startup_main", side_effect=record_install):
        assert postoffice_install.main(None, conn=object()) is True

    assert events == ["superuser", "engine-schema", "role", "ddl", "role"]


def test_install_stops_before_role_creation_if_engine_expiry_migration_is_missing():
    events = []

    with patch(
        "postoffice.install.checksuperuser.main",
        side_effect=lambda *args, **kwargs: events.append("superuser") or True,
    ), patch(
        "postoffice.install._check_engine_account_expiry_column",
        side_effect=lambda *args, **kwargs: events.append("engine-schema") or False,
    ), patch(
        "postoffice.install._ensure_sasl_database_role",
        side_effect=lambda *args, **kwargs: events.append("role") or True,
    ), patch(
        "postoffice.install.startup.startup_main",
        side_effect=lambda *args, **kwargs: events.append("ddl") or True,
    ):
        assert postoffice_install.main(None, conn=object()) is False

    assert events == ["superuser", "engine-schema"]


def test_install_checks_bbsengine_expiry_migration_before_role_creation():
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "has_member_table": True,
        "has_accountexpires": False,
    }
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._check_engine_account_expiry_column(object()) is False

    assert "accountexpires" in cursor.execute.call_args.args[0]


def test_install_requires_engine_member_approval_helper():
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "has_member_table": True,
        "has_accountexpires": True,
        "has_member_approval_helper": False,
    }
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._check_engine_account_expiry_column(object()) is False

    assert "engine.member_is_approved(text)" in cursor.execute.call_args.args[0]


def test_install_requires_engine_member_sysop_helper():
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "has_member_table": True,
        "has_accountexpires": True,
        "has_member_approval_helper": True,
        "has_member_sysop_helper": False,
    }
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._check_engine_account_expiry_column(object()) is False

    assert "engine.member_is_sysop(text)" in cursor.execute.call_args.args[0]


def test_install_requires_approval_function_owner_view_access():
    cursor = MagicMock()
    cursor.fetchone.return_value = {
        "has_member_table": True,
        "has_accountexpires": True,
        "has_member_approval_helper": True,
        "has_member_sysop_helper": True,
        "zoid6_can_read_member_moniker": False,
    }
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._check_engine_account_expiry_column(object()) is False

    assert "has_column_privilege" in cursor.execute.call_args.args[0]


def test_install_creates_missing_configured_role_with_createrol():
    conn = object()
    with patch(
        "postoffice.config.get_postoffice_sasl_database_role",
        return_value="cyrus_sasl",
    ), patch("postoffice.install.database.rolexists", return_value=False) as exists, patch(
        "postoffice.install.database.createrol", return_value=True
    ) as create, patch(
        "postoffice.install._verify_sasl_database_role", return_value=True
    ) as verify:
        assert postoffice_install._ensure_sasl_database_role(None, conn) is True

    exists.assert_called_once_with(None, "cyrus_sasl", conn=conn)
    create.assert_called_once_with(
        None,
        "cyrus_sasl",
        conn=conn,
        login=True,
        superuser=False,
        createdb=False,
        createrole=False,
        inherit=False,
        replication=False,
    )
    verify.assert_called_once_with(conn, "cyrus_sasl")


def test_install_does_not_recreate_existing_role_and_rejects_unsafe_role():
    conn = object()
    with patch(
        "postoffice.config.get_postoffice_sasl_database_role",
        return_value="cyrus_sasl",
    ), patch("postoffice.install.database.rolexists", return_value=True), patch(
        "postoffice.install.database.createrol"
    ) as create, patch(
        "postoffice.install._verify_sasl_database_role", return_value=False
    ) as verify:
        assert postoffice_install._ensure_sasl_database_role(None, conn) is False

    create.assert_not_called()
    verify.assert_called_once_with(conn, "cyrus_sasl")


def test_install_reuses_existing_safe_role_without_recreating_it():
    conn = object()
    with patch(
        "postoffice.config.get_postoffice_sasl_database_role",
        return_value="cyrus_sasl",
    ), patch("postoffice.install.database.rolexists", return_value=True), patch(
        "postoffice.install.database.createrol"
    ) as create, patch(
        "postoffice.install._verify_sasl_database_role", return_value=True
    ) as verify:
        assert postoffice_install._ensure_sasl_database_role(None, conn) is True

    create.assert_not_called()
    verify.assert_called_once_with(conn, "cyrus_sasl")


def test_install_role_audit_accepts_passwordless_noinherit_role_without_memberships():
    conn = object()
    expected_attributes = {
        "rolcanlogin": True,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolinherit": False,
        "rolreplication": False,
        "rolbypassrls": False,
        "password_is_null": True,
        "has_no_memberships": True,
    }
    cursor = MagicMock()
    cursor.fetchone.return_value = expected_attributes
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._verify_sasl_database_role(
            conn, "cyrus_sasl"
        ) is True


@pytest.mark.parametrize(
    ("attribute", "unsafe_value"),
    [
        ("rolsuper", True),
        ("rolcreatedb", True),
        ("rolcreaterole", True),
        ("rolinherit", True),
        ("rolreplication", True),
        ("rolbypassrls", True),
        ("password_is_null", False),
        ("has_no_memberships", False),
    ],
)
def test_install_role_audit_rejects_unsafe_attributes(attribute, unsafe_value):
    attributes = {
        "rolcanlogin": True,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolinherit": False,
        "rolreplication": False,
        "rolbypassrls": False,
        "password_is_null": True,
        "has_no_memberships": True,
    }
    attributes[attribute] = unsafe_value
    cursor = MagicMock()
    cursor.fetchone.return_value = attributes
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor

    with patch("postoffice.install.database.cursor", return_value=cursor_context):
        assert postoffice_install._verify_sasl_database_role(
            object(), "cyrus_sasl"
        ) is False
