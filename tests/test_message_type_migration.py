"""Postoffice upgrades legacy routing data to the canonical message_type name."""

from pathlib import Path
import inspect

from postoffice import startup


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "src" / "postoffice" / "sql" / "message_routing.sql"
MIGRATION = ROOT / "src" / "postoffice" / "sql" / "message_routing_type_migration.sql"


def test_fresh_message_routing_schema_uses_message_type():
    sql = SCHEMA.read_text(encoding="utf-8").lower()
    assert "message_type text" in sql
    assert "notification_type" not in sql


def test_migration_renames_and_preserves_existing_routing_values():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "rename column notification_type to message_type" in sql
    assert "coalesce(message_type, notification_type)" in sql
    assert "drop column notification_type" in sql
    assert "add column message_type text" in sql


def test_startup_runs_the_migration_after_creating_tables():
    source = inspect.getsource(startup.startup_main)
    table_install = source.index('("postoffice.message_routing", "message_routing.sql")')
    migration = source.index('"message_routing_type_migration.sql"')
    grants = source.index("_apply_cyrus_sasl_grants(args, conn)")
    assert table_install < migration < grants
