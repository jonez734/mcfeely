"""Security checks for the reusable OpenSSL-backed SASL password setter."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
from unittest.mock import MagicMock, patch

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "set_sasl_password.py"
SPEC = importlib.util.spec_from_file_location("set_sasl_password_script", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
set_sasl_password_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(set_sasl_password_script)


def test_openssl_receives_password_on_stdin_not_arguments():
    secret = "not-a-real-password"
    result = subprocess.CompletedProcess(
        args=["openssl"], returncode=0, stdout=b"$6$example$hash\n", stderr=b""
    )
    with patch.object(
        set_sasl_password_script.subprocess, "run", return_value=result
    ) as run:
        crypt_hash = set_sasl_password_script.openssl_sha512_crypt(secret)

    assert crypt_hash == "$6$example$hash"
    command = run.call_args.args[0]
    assert command == ["openssl", "passwd", "-6", "-stdin"]
    assert secret not in command
    assert run.call_args.kwargs["input"] == (secret + "\n").encode()


def test_store_hash_uses_parameters_and_requires_canonical_approval():
    conn = MagicMock()
    conn_context = MagicMock()
    conn_context.__enter__.return_value = conn
    cursor = MagicMock()
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor
    conn.cursor.return_value = cursor_context
    cursor.fetchone.return_value = (True,)

    with patch.object(
        set_sasl_password_script.psycopg, "connect", return_value=conn_context
    ) as connect:
        set_sasl_password_script.store_hash(
            database="zoid6",
            db_user="jam",
            socket_dir="/run/postgresql",
            member_moniker="jam",
            updated_by="jam",
            crypt_hash="$6$example$hash",
        )

    connect.assert_called_once_with(
        dbname="zoid6", user="jam", host="/run/postgresql"
    )
    assert cursor.execute.call_args_list[0].args[1] == ("jam",)
    assert cursor.execute.call_args_list[1].args[1] == (
        "jam",
        "$6$example$hash",
        "jam",
    )
    assert "ON CONFLICT (member_moniker)" in cursor.execute.call_args_list[1].args[0]


def test_store_hash_refuses_member_without_approved_flag():
    conn = MagicMock()
    conn_context = MagicMock()
    conn_context.__enter__.return_value = conn
    cursor = MagicMock()
    cursor_context = MagicMock()
    cursor_context.__enter__.return_value = cursor
    conn.cursor.return_value = cursor_context
    cursor.fetchone.return_value = (False,)

    with patch.object(
        set_sasl_password_script.psycopg, "connect", return_value=conn_context
    ):
        with pytest.raises(RuntimeError, match="is not approved"):
            set_sasl_password_script.store_hash(
                database="zoid6",
                db_user="jam",
                socket_dir="/run/postgresql",
                member_moniker="jam",
                updated_by="jam",
                crypt_hash="$6$example$hash",
            )

    assert cursor.execute.call_count == 1


def test_main_never_prints_password_or_hash(monkeypatch, capsys):
    secret = "not-a-real-password"
    crypt_hash = "$6$example$hash"
    prompts = iter([secret, secret])
    monkeypatch.setattr(
        set_sasl_password_script.sys,
        "stdin",
        type("TTY", (), {"isatty": lambda self: True})(),
    )
    monkeypatch.setattr(
        set_sasl_password_script.getpass, "getpass", lambda _prompt: next(prompts)
    )
    monkeypatch.setattr(
        set_sasl_password_script, "openssl_sha512_crypt", lambda _password: crypt_hash
    )
    store_hash = MagicMock()
    monkeypatch.setattr(set_sasl_password_script, "store_hash", store_hash)

    assert set_sasl_password_script.main(["jam", "--databasename", "zoid6"]) == 0
    output = capsys.readouterr().out
    assert "Updated enabled SHA-512 SASL password for jam." in output
    assert secret not in output
    assert crypt_hash not in output
    assert store_hash.call_args.kwargs["database"] == "zoid6"
