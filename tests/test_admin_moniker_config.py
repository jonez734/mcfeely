import json
import os
import subprocess
import sys
from importlib import resources
from pathlib import Path

import pytest

from postoffice import __main__ as postoffice_main
from postoffice.config import (
    get_postoffice_admin_moniker,
    get_postoffice_sasl_database_role,
    load_postoffice_defaults,
    render_cyrus_admins_config,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RENDERER = PROJECT_ROOT / "etc-postoffice" / "render_imapd_conf.py"
IMAPD_TEMPLATE = PROJECT_ROOT / "etc-postoffice" / "imapd.conf"
INSTALLER_DIR = PROJECT_ROOT / "etc-postoffice"
PACKAGE_JSON = PROJECT_ROOT / "src" / "postoffice" / "postoffice.json"


def test_postoffice_json_is_packaged_with_jam_admin_default():
    packaged_json = resources.files("postoffice").joinpath("postoffice.json")
    assert packaged_json.is_file()
    config = json.loads(packaged_json.read_text(encoding="utf-8"))
    assert config["postoffice"]["admin_moniker"] == "jam"
    assert '"postoffice.json"' in (PROJECT_ROOT / "pyproject.toml").read_text(
        encoding="utf-8"
    )


def test_postoffice_defaults_load_packaged_json(monkeypatch, tmp_path):
    from postoffice import config as config_module

    monkeypatch.setattr(
        config_module, "get_package_data_path", lambda _name: tmp_path / "missing-bed.json"
    )
    defaults = load_postoffice_defaults()
    assert defaults["postoffice"]["admin_moniker"] == "jam"


def test_sasl_database_role_comes_from_package_config_and_supports_override(monkeypatch):
    packaged = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    assert get_postoffice_sasl_database_role(packaged) == "cyrus_sasl"

    monkeypatch.setenv("POSTOFFICE_SASL_DATABASE_ROLE", "postoffice_auth")
    assert get_postoffice_sasl_database_role(packaged) == "postoffice_auth"

    monkeypatch.setenv("POSTOFFICE_SASL_DATABASE_ROLE", "invalid role")
    with pytest.raises(ValueError):
        get_postoffice_sasl_database_role(packaged)


def test_cyrus_renderer_defaults_to_postoffice_package_json():
    renderer = (INSTALLER_DIR / "render_imapd_conf.py").read_text(encoding="utf-8")
    assert '"src" / "postoffice" / "postoffice.json"' in renderer
    assert '"/etc/postoffice/postoffice.json"' not in renderer


def test_runtime_config_defaults_to_package_data_not_etc(monkeypatch):
    monkeypatch.delenv("POSTOFFICE_CONFIG_FILE", raising=False)
    calls = []

    def fake_load_config(**kwargs):
        calls.append(kwargs)
        return {}

    monkeypatch.setattr(postoffice_main, "load_postoffice_config", fake_load_config)
    postoffice_main._load_imap_settings()
    assert calls == [{"config_file": None}]

    calls.clear()
    postoffice_main._load_smtp_settings()
    assert calls == [{"config_file": None}]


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


@pytest.mark.parametrize(
    "value", ["", "bad role", "UpperCase", "jam\nadmins: root", "role;DROP"]
)
def test_sasl_database_role_rejects_noncanonical_values(value, monkeypatch):
    monkeypatch.delenv("POSTOFFICE_SASL_DATABASE_ROLE", raising=False)
    with pytest.raises(ValueError):
        get_postoffice_sasl_database_role(
            {"postoffice": {"sasl_database_role": value}}
        )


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
