"""Guard the Cyrus 3.12 configuration files and local systemd unit."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "etc-postoffice"


def _directives(path: Path) -> dict[str, str]:
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip()
        if not value or ":" not in value:
            continue
        key, content = value.split(":", 1)
        result[key.strip()] = content.strip()
    return result


def test_imapd_config_uses_standard_storage_tls_sasl_and_namespace_keys():
    conf = _directives(CONFIG_DIR / "imapd.conf")
    assert conf["configdirectory"] == "/var/lib/imap"
    assert conf["defaultpartition"] == "default"
    assert conf["partition-default"] == "/var/spool/imap"
    assert conf["tls_required"] == "yes"
    assert conf["allowplaintext"] == "no"
    assert conf["sasl_pwcheck_method"] == "saslauthd"
    assert conf["sasl_saslauthd_path"].endswith("/mux")
    assert conf["unixhierarchysep"] == "yes"
    assert conf["sharedprefix"] == "shared"
    assert conf["annotation_definitions"] == "/etc/imapd.annotations"
    assert "annotation_providers" not in conf
    assert "enable_annotate" not in conf


def test_annotation_definitions_use_cyrus_312_six_field_syntax():
    lines = [
        line.strip()
        for line in (CONFIG_DIR / "imapd.annotations").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert len(lines) == 2
    assert lines == [
        "/vendor/mcfeely/claimed-by, message, string, backend, value.shared, n",
        "/vendor/mcfeely/claimed-at, message, string, backend, value.shared, n",
    ]
    assert all(len(line.split(",")) == 6 for line in lines)


def test_systemd_unit_keeps_master_foreground_and_uses_standard_config_paths():
    unit = (CONFIG_DIR / "cyrus-imapd.service").read_text(encoding="utf-8")
    assert "Type=simple" in unit
    assert "master -D -C /etc/imapd.conf -M /etc/cyrus.conf" in unit
    assert "KillMode=process" in unit
    assert "ExecReload=/bin/kill -HUP $MAINPID" in unit
    assert "User=cyrus" not in unit


def test_installer_targets_standard_cyrus_and_local_unit_locations():
    makefile = (CONFIG_DIR / "Makefile").read_text(encoding="utf-8")
    assert "../src/postoffice/postoffice.json" in makefile
    assert "/etc/postoffice/postoffice.json" not in makefile
    assert '"$(ETCDIR)/cyrus.conf"' in makefile
    assert '"$(ETCDIR)/imapd.conf"' in makefile
    assert '"$(ETCDIR)/imapd.annotations"' in makefile
    assert '$(ETCDIR)/systemd/system' in makefile
    assert '"$(POSTOFFICE)/imapd.conf"' not in makefile
