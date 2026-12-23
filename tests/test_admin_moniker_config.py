import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from postoffice.config import (
    get_postoffice_admin_moniker,
    render_cyrus_admins_config,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RENDERER = PROJECT_ROOT / "etc-postoffice" / "render_imapd_conf.py"
IMAPD_TEMPLATE = PROJECT_ROOT / "etc-postoffice" / "imapd.conf"
INSTALLER_DIR = PROJECT_ROOT / "etc-postoffice"


def test_admin_moniker_uses_test_json_key_jam(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_ADMIN_MONIKER", raising=False)
    config = {"postoffice": {"admin_moniker": "jam"}}

    assert get_postoffice_admin_moniker(config, required=True) == "jam"
    rendered = render_cyrus_admins_config("admins: cyrus\n", config)
    assert rendered == "admins: jam\n"


def test_admin_moniker_environment_overrides_json(monkeypatch):
    monkeypatch.setenv("POSTOFFICE_ADMIN_MONIKER", "jam")
    config = {"postoffice": {"admin_moniker": "alice"}}

    assert get_postoffice_admin_moniker(config, required=True) == "jam"


def test_admin_moniker_is_optional_until_required():
    assert get_postoffice_admin_moniker({"postoffice": {}}) is None
    with pytest.raises(ValueError, match="admin_moniker"):
        get_postoffice_admin_moniker({"postoffice": {}}, required=True)


@pytest.mark.parametrize("value", ["", "jam alice", "jam\nadmins: root", "jam#comment"])
def test_admin_moniker_rejects_empty_or_injected_values(value, monkeypatch):
    monkeypatch.delenv("POSTOFFICE_ADMIN_MONIKER", raising=False)
    with pytest.raises(ValueError):
        get_postoffice_admin_moniker(
            {"postoffice": {"admin_moniker": value}}, required=True
        )


def test_render_requires_exactly_one_active_admins_directive():
    config = {"postoffice": {"admin_moniker": "jam"}}
    with pytest.raises(ValueError, match="exactly one"):
        render_cyrus_admins_config("allowplaintext: no\n", config)
    with pytest.raises(ValueError, match="exactly one"):
        render_cyrus_admins_config("admins: cyrus\nadmins: other\n", config)


def test_install_renderer_writes_jam_to_temporary_output(tmp_path, monkeypatch):
    monkeypatch.delenv("POSTOFFICE_ADMIN_MONIKER", raising=False)
    config_path = tmp_path / "postoffice.json"
    output_path = tmp_path / "imapd.conf"
    config_path.write_text(
        json.dumps({"postoffice": {"admin_moniker": "jam"}}), encoding="utf-8"
    )
    child_env = os.environ.copy()
    child_env.pop("POSTOFFICE_ADMIN_MONIKER", None)

    result = subprocess.run(
        [
            sys.executable,
            str(RENDERER),
            "--source",
            str(IMAPD_TEMPLATE),
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=child_env,
    )

    assert result.returncode == 0, result.stderr
    rendered = output_path.read_text(encoding="utf-8")
    assert "admins: jam" in rendered
    assert "admins: cyrus" not in rendered
    assert rendered.count("admins:") == 1


def test_installer_does_not_install_or_remove_unverified_sql_credentials(tmp_path):
    for target in ("install", "uninstall"):
        result = subprocess.run(
            ["make", "-n", target, f"DESTDIR={tmp_path}"],
            cwd=INSTALLER_DIR,
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        assert "sql.dbnpass" not in result.stdout
        assert "/sasl2/sql.conf" not in result.stdout

    assert "sasl2-sql.dbnpass.template" not in (INSTALLER_DIR / "Makefile").read_text(
        encoding="utf-8"
    )
