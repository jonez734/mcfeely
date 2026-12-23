"""Offline safety tests for the Jam fixture utility's read-only mode."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "add-jam-imap-fixtures.py"
SPEC = importlib.util.spec_from_file_location("jam_fixture_script", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
FIXTURE_SCRIPT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE_SCRIPT)


@pytest.mark.parametrize(
    ("existing_suffixes", "expected_status", "expected_missing"),
    [
        ({"001", "002", "003"}, 0, []),
        ({"001", "003"}, 1, ["postoffice-jam-fixture-002"]),
    ],
)
def test_check_only_reports_ids_without_appending(
    monkeypatch,
    capsys,
    existing_suffixes: set[str],
    expected_status: int,
    expected_missing: list[str],
) -> None:
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--check-only"])
    monkeypatch.setattr(FIXTURE_SCRIPT.getpass, "getpass", lambda _prompt: "test-only")

    fixtures = FIXTURE_SCRIPT.build_fixtures()
    existing = {
        fixture_id
        for fixture_id, _message in fixtures
        if fixture_id.rsplit("-", 1)[-1] in existing_suffixes
    }
    monkeypatch.setattr(FIXTURE_SCRIPT, "existing_fixture_ids", lambda *_args: existing)

    def unexpected_append(*_args, **_kwargs):
        raise AssertionError("--check-only must never append messages")

    monkeypatch.setattr(FIXTURE_SCRIPT, "append_fixtures", unexpected_append)

    assert FIXTURE_SCRIPT.main() == expected_status
    output = capsys.readouterr().out
    for fixture_id, _message in fixtures:
        expected = "MISSING" if fixture_id in expected_missing else "present"
        assert f"{fixture_id}: {expected}" in output
