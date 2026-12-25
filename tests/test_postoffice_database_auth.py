"""Postoffice package DB defaults and Bed auth call-site contract."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from contextlib import nullcontext
from importlib import resources
from unittest.mock import MagicMock, patch

from postoffice import __main__ as postoffice_main
from postoffice import auth as postoffice_auth
from postoffice.config import get_postoffice_database_name, load_postoffice_defaults


def test_packaged_postoffice_json_contains_database_name():
    resource = resources.files("postoffice").joinpath("postoffice.json")
    assert resource.is_file()
    config = json.loads(resource.read_text(encoding="utf-8"))
    assert config["database"]["name"] == "zoid6"


def test_database_name_config_and_environment_precedence(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_DATABASE", raising=False)
    monkeypatch.delenv("BBSENGINE6_DBNAME", raising=False)
    config = {"database": {"name": "postoffice_db"}}
    assert get_postoffice_database_name(config) == "postoffice_db"

    monkeypatch.setenv("BBSENGINE6_DBNAME", "engine_db")
    assert get_postoffice_database_name(config) == "engine_db"
    monkeypatch.setenv("POSTOFFICE_DATABASE", "postoffice_override")
    assert get_postoffice_database_name(config) == "postoffice_override"


def test_cli_uses_packaged_database_default_and_honors_flag(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_DATABASE", raising=False)
    monkeypatch.delenv("BBSENGINE6_DBNAME", raising=False)
    with patch.object(
        postoffice_main,
        "load_postoffice_config",
        return_value={"database": {"name": "zoid6"}},
    ):
        parser = postoffice_main._build_parser()
        assert parser.parse_args(["--startup"]).databasename == "zoid6"
        assert (
            parser.parse_args(["--startup", "--databasename", "otherdb"]).databasename
            == "otherdb"
        )


def test_postoffice_parser_does_not_inherit_bed_service_database_user(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_DATABASEUSER", raising=False)
    monkeypatch.delenv("BBSENGINE6_DBUSER", raising=False)
    with patch.object(
        postoffice_main,
        "load_postoffice_config",
        return_value={"database": {"name": "zoid6"}},
    ), patch.object(postoffice_main.getpass, "getuser", return_value="jam"):
        args = postoffice_main._build_parser().parse_args(["--startup"])
    assert args.databaseuser == "jam"
    assert args.databasepassword is None


def test_postoffice_database_user_override_precedence(monkeypatch):
    monkeypatch.setenv("POSTOFFICE_DATABASEUSER", "postoffice_login")
    monkeypatch.setenv("POSTOFFICE_DATABASEPASSWORD", "postoffice-password")
    monkeypatch.setenv("BBSENGINE6_DBUSER", "bed")
    monkeypatch.setenv("BBSENGINE6_DBPASSWORD", "bed-password")
    with patch.object(
        postoffice_main,
        "load_postoffice_config",
        return_value={
            "database": {
                "name": "zoid6",
                "user": "config_login",
                "password": "config-password",
            }
        },
    ):
        args = postoffice_main._build_parser().parse_args(["--startup"])
    assert args.databaseuser == "postoffice_login"
    assert args.databasepassword == "postoffice-password"

    monkeypatch.delenv("POSTOFFICE_DATABASEUSER")
    monkeypatch.delenv("POSTOFFICE_DATABASEPASSWORD")
    with patch.object(
        postoffice_main,
        "load_postoffice_config",
        return_value={
            "database": {
                "name": "zoid6",
                "user": "config_login",
                "password": "config-password",
            }
        },
    ):
        args = postoffice_main._build_parser().parse_args(["--startup"])
    assert args.databaseuser == "config_login"
    assert args.databasepassword == "config-password"


def test_postoffice_invoking_user_wins_over_bed_database_environment(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_DATABASEUSER", raising=False)
    monkeypatch.delenv("POSTOFFICE_DATABASEPASSWORD", raising=False)
    monkeypatch.setenv("BBSENGINE6_DBUSER", "bed")
    monkeypatch.setenv("BBSENGINE6_DBPASSWORD", "bed-password")
    with patch.object(
        postoffice_main,
        "load_postoffice_config",
        return_value={"database": {"name": "zoid6"}},
    ), patch.object(postoffice_main.getpass, "getuser", return_value="jam"):
        args = postoffice_main._build_parser().parse_args(["--startup"])

    assert args.databaseuser == "jam"
    assert args.databasepassword is None


def test_bed_database_credentials_are_not_inherited_by_postoffice(monkeypatch, tmp_path):
    from postoffice import config as postoffice_config

    bed_config = tmp_path / "bed.json"
    bed_config.write_text(
        json.dumps(
            {
                "database": {
                    "user": "bed",
                    "password": "bed-secret",
                    "host": "db.internal",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        postoffice_config, "get_package_data_path", lambda _filename: bed_config
    )

    config = load_postoffice_defaults()
    assert config["database"]["name"] == "zoid6"
    assert config["database"]["host"] == "db.internal"
    assert "user" not in config["database"]
    assert "password" not in config["database"]


def test_external_bed_config_credentials_are_not_inherited_by_postoffice(
    monkeypatch, tmp_path
):
    from postoffice import config as postoffice_config

    bed_config = tmp_path / "bed.json"
    bed_config.write_text(
        json.dumps({"database": {"user": "bed", "password": "bed-secret"}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BED_CONFIG", str(bed_config))
    monkeypatch.delenv("POSTOFFICE_CONFIG_FILE", raising=False)
    monkeypatch.setattr(
        postoffice_config,
        "get_package_data_path",
        lambda _filename: tmp_path / "missing-bed-package.json",
    )

    config = postoffice_config.load_config()
    assert config["database"]["name"] == "zoid6"
    assert "user" not in config["database"]
    assert "password" not in config["database"]


def test_sysop_check_calls_the_bbsengine_definer_helper_not_flag_table():
    args = Namespace()
    conn = object()
    pool = object()
    cursor = MagicMock()
    cursor.fetchone.return_value = {"value": True}
    cursor_context = nullcontext(cursor)

    with patch.object(
        postoffice_main.database, "connect", return_value=nullcontext(conn)
    ), patch.object(
        postoffice_main.database, "cursor", return_value=cursor_context
    ):
        assert postoffice_main.check_sysop_flag(args, "jam", pool) is True

    query = cursor.execute.call_args.args[0]
    assert "engine.member_is_sysop(%s::text)" in query
    assert "engine.map_member_flag" not in query


def test_postoffice_adapter_uses_bed_util_and_returns_authenticated_moniker():
    args = Namespace(loginid=None, token_file=None, account=None, verbose=False)
    with patch(
        "bed.util.authenticate", return_value=("ok", "token-value", "jam")
    ) as authenticate:
        assert postoffice_auth.authenticate(args) == "jam"

    authenticate.assert_called_once_with(
        title="postoffice auth",
        store_token=True,
        moniker="",
        token_file=None,
        account=None,
        debug=False,
    )


def test_postoffice_adapter_refuses_invalid_bed_auth():
    args = Namespace(loginid=None, token_file=None, account=None, verbose=False)
    with patch(
        "bed.util.authenticate", return_value=("token_invalid", "", "")
    ):
        assert postoffice_auth.authenticate(args) is None


def test_postoffice_adapter_explains_missing_bed_util(monkeypatch):
    args = Namespace(loginid=None, token_file=None, account=None, verbose=False)
    monkeypatch.setitem(sys.modules, "bed.util", None)
    with patch("postoffice.auth.io.echo") as echo:
        assert postoffice_auth.authenticate(args) is None

    message = echo.call_args.args[0]
    assert "bed.util.authenticate" in message
    assert "same Python environment" in message
    assert "different zoid6 or Bed daemon venv" in message
    assert echo.call_args.kwargs["level"] == "error"


def test_member_command_authenticates_and_ignores_cli_loginid():
    captured = []
    handler = MagicMock(side_effect=lambda args: captured.append(args) or 0)
    tui_spec = postoffice_main.COMMAND_REGISTRY["tui"]
    with patch.dict(
        postoffice_main.COMMAND_REGISTRY,
        {
            "tui": postoffice_main.CommandSpec(
                handler,
                tui_spec.description,
                bed_auth=tui_spec.bed_auth,
                sysop_only=tui_spec.sysop_only,
            )
        },
    ), patch.object(postoffice_auth, "authenticate", return_value="jam") as auth, patch(
        "bbsengine6.module.run", return_value=True
    ), patch.object(
        postoffice_main.database,
        "context_pool",
        return_value=nullcontext(object()),
    ), patch.object(postoffice_main, "check_sysop_flag", return_value=True):
        assert postoffice_main.main(None, argv=["tui", "--loginid", "forged"]) is True

    auth.assert_called_once()
    assert captured[0].loginid == "jam"
    assert captured[0].issuperuser is True
    assert captured[0]._postoffice_bed_authenticated is True


def test_invalid_bed_auth_stops_before_bbs_startup():
    with patch.object(postoffice_auth, "authenticate", return_value=None), patch(
        "bbsengine6.module.run"
    ) as module_run:
        assert postoffice_main.main(None, argv=["tui"]) is False
    module_run.assert_not_called()


def test_imap_diagnostics_do_not_require_bed_token():
    with patch.object(postoffice_auth, "authenticate") as auth, patch(
        "bbsengine6.module.run", return_value=True
    ), patch.object(postoffice_main, "handle_imap_check", return_value=True):
        assert postoffice_main.main(None, argv=["imap-check"]) is True
    auth.assert_not_called()
