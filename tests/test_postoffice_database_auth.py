"""Postoffice package DB defaults and Bed auth call-site contract."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from contextlib import nullcontext
from importlib import resources
from unittest.mock import patch

from postoffice import __main__ as postoffice_main
from postoffice import auth as postoffice_auth
from postoffice.config import get_postoffice_database_name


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
    with patch.object(postoffice_auth, "authenticate", return_value="jam") as auth, patch(
        "bbsengine6.module.run", return_value=True
    ), patch.object(
        postoffice_main.database,
        "context_pool",
        return_value=nullcontext(object()),
    ), patch.object(postoffice_main, "check_sysop_flag", return_value=True), patch.object(
        postoffice_main,
        "handle_tui",
        side_effect=lambda args: captured.append(args) or 0,
    ):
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
