# startup.py
# Startup initialization for Postoffice password management
# Sets up encryption keys and validates configuration
# Can be run directly from bash: python -m postoffice.startup

import os
import sys
import base64
from typing import Optional, Dict, Any

from bbsengine6.io import echo

import binascii


def _read_key_file(path: str, verbose: bool = False) -> Optional[bytes]:
    """
    Read a 32-byte base64-encoded key from a file.

    Returns the key bytes on success. Returns None (after printing a
    one-line ERROR) if the file is missing, unreadable (OSError including
    PermissionError), has insecure permissions, is empty, contains
    invalid base64, or has the wrong byte length. Does not raise.

    The ``verbose`` flag demotes the OSError warning (e.g. a system-wide
    key file that's unreadable while a user-level fallback succeeds) to
    debug level so it doesn't appear in normal output.
    """
    if not os.path.exists(path):
        return None
    try:
        stat_info = os.stat(path)
        if stat_info.st_mode & 0o077:
            echo(
                f"WARNING: {path} has insecure permissions (should be 0600)",
                level="warning",
            )
            echo(f"  Fix with: chmod 600 {path}", level="warning")
            return None
        with open(path, "r") as f:
            key_b64 = f.read().strip()
    except OSError as e:
        # PermissionError, IsADirectoryError, race-condition FileNotFoundError, etc.
        # Demote to debug unless verbose; a later fallback may succeed.
        level = "warning" if verbose else "debug"
        echo(f"WARNING: Failed to read {path}: {e}", level=level)
        return None
    except UnicodeDecodeError as e:
        # File is not valid UTF-8 (e.g. raw binary garbage, not a base64 string).
        echo(f"WARNING: {path} is not a text file: {e}", level="warning")
        return None

    if not key_b64:
        echo(f"WARNING: {path} is empty", level="warning")
        return None
    try:
        key_bytes = base64.b64decode(key_b64)
    except binascii.Error as e:
        echo(f"WARNING: {path} is not valid base64: {e}", level="warning")
        return None
    if len(key_bytes) != 32:
        echo(
            f"WARNING: {path} must contain 32 bytes (got {len(key_bytes)})",
            level="warning",
        )
        return None
    return key_bytes


def get_encryption_key() -> Optional[bytes]:
    """
    Get encryption key from various sources in priority order.

    Priority:
    1. POSTOFFICE_PASSWORD_KEY environment variable
    2. /etc/postoffice/password.key file
    3. ~/.postoffice/password.key file
    4. None (not found in any source)

    Each source is tried in order; a failure in one (invalid content,
    missing file, unreadable file, etc.) falls through to the next.
    The env var is treated as a hint, not a hard override: if it is set
    but invalid, the file sources are still tried.

    Returns:
        32-byte key, or None if no source yielded a valid key
    """
    # Try environment variable first (fastest, development)
    key_b64 = os.environ.get("POSTOFFICE_PASSWORD_KEY")
    if key_b64:
        try:
            key_bytes = base64.b64decode(key_b64)
            if len(key_bytes) == 32:
                return key_bytes
            echo(
                f"WARNING: POSTOFFICE_PASSWORD_KEY must be 32 bytes (got {len(key_bytes)})",
                level="warning",
            )
        except Exception as e:
            echo(
                f"WARNING: POSTOFFICE_PASSWORD_KEY is not valid base64: {e}",
                level="warning",
            )
        # fall through to file sources

    # Try system-wide key file (production)
    key = _read_key_file(
        "/etc/postoffice/password.key",
        verbose=getattr(get_encryption_key, "_verbose", False),
    )
    if key is not None:
        if getattr(get_encryption_key, "_verbose", False):
            echo("Loaded encryption key from /etc/postoffice/password.key", level="debug")
        return key

    # Try user key file (personal development)
    key = _read_key_file(
        os.path.expanduser("~/.postoffice/password.key"),
        verbose=getattr(get_encryption_key, "_verbose", False),
    )
    if key is not None:
        if getattr(get_encryption_key, "_verbose", False):
            echo("Loaded encryption key from ~/.postoffice/password.key", level="debug")
        return key

    return None


def show_key_setup_help():
    """Show help for setting up encryption key."""
    echo("\nTo set up encryption key, choose one method:")
    echo("\n1. Environment Variable (Development/Testing):")
    echo("   export POSTOFFICE_PASSWORD_KEY=$(openssl rand -base64 32)")

    echo("\n2. System-wide File (Single Server):")
    echo("   KEY=$(openssl rand -base64 32)")
    echo('   echo "$KEY" | sudo tee /etc/postoffice/password.key')
    echo("   sudo chmod 600 /etc/postoffice/password.key")
    echo("   sudo chown postoffice:postoffice /etc/postoffice/password.key")

    echo("\n3. User File (Personal Development):")
    echo("   mkdir -p ~/.postoffice")
    echo("   openssl rand -base64 32 > ~/.postoffice/password.key")
    echo("   chmod 600 ~/.postoffice/password.key")

    echo("\nAfter setup, verify with:")
    echo("   python -m postoffice.startup --check")
    echo()


def validate_encryption_key(verbose: bool = False) -> bool:
    """
    Validate that encryption key is available and valid.

    Args:
        verbose: If True, show debug messages

    Returns:
        True if valid, False otherwise
    """
    assert callable(get_encryption_key)
    get_encryption_key.__dict__["_verbose"] = verbose  # type: ignore[attr-defined]

    key = get_encryption_key()

    if key is None:
        echo("ERROR: POSTOFFICE_PASSWORD_KEY not found")
        show_key_setup_help()
        return False

    if verbose:
        echo(f"✓ Encryption key valid ({len(key)} bytes)", level="debug")
    return True


def validate_password_config() -> Dict[str, str]:
    """
    Validate password system configuration.

    Returns:
        Dict with 'cipher' and 'storage' keys, or empty dict on error
    """
    cipher = os.environ.get("PASSWORD_CIPHER", "aes256gcm")
    storage = os.environ.get("PASSWORD_STORAGE", "postgresql")

    # Validate cipher
    valid_ciphers = ["aes256gcm", "plaintext"]
    if cipher not in valid_ciphers:
        echo(
            f"WARNING: Unknown PASSWORD_CIPHER '{cipher}', using default 'aes256gcm'"
        )
        cipher = "aes256gcm"

    # Validate storage
    valid_storages = ["postgresql"]
    if storage not in valid_storages:
        echo(
            f"WARNING: Unknown PASSWORD_STORAGE '{storage}', using default 'postgresql'"
        )
        storage = "postgresql"

    return {"cipher": cipher, "storage": storage}


def initialize_password_system(verbose: bool = False) -> bool:
    """
    Initialize the password management system.

    Checks encryption key, validates configuration, and logs startup info.

    Args:
        verbose: If True, show debug messages

    Returns:
        True if initialization successful, False otherwise
    """
    if getattr(initialize_password_system, "_initialized", False):
        return True

    if verbose:
        echo("Initializing password management system...", level="debug")

    # Validate encryption key
    if not validate_encryption_key(verbose=verbose):
        return False

    # Validate configuration
    config = validate_password_config()
    if not config:
        return False

    if verbose:
        echo(
            f"✓ Password system initialized: cipher={config['cipher']}, storage={config['storage']}",
            level="debug"
        )

    assert callable(initialize_password_system)
    initialize_password_system.__dict__["_initialized"] = True  # type: ignore[attr-defined]
    return True


def check_database_schema(args: Any, verbose: bool = False) -> bool:
    """
    Check if postoffice database schema is initialized.

    Args:
        args: bbsengine6 args object with database connection
        verbose: If True, show debug messages

    Returns:
        True if schema exists, False otherwise
    """
    try:
        from bbsengine6 import database

        with database.connect(args) as conn:
            with conn.cursor() as cur:
                # Check if postoffice schema exists
                cur.execute(
                    """
                    SELECT schema_name
                    FROM information_schema.schemata
                    WHERE schema_name = 'postoffice'
                """
                )
                result = cur.fetchone()
                if result:
                    if verbose:
                        echo("✓ postoffice schema exists", level="debug")
                    return True
                else:
                    if verbose:
                        echo(
                            "WARNING: postoffice schema not found in database"
                        )
                    return False
    except Exception as e:
        if verbose:
            echo(f"WARNING: Could not check database schema: {e}")
        return False


def startup(args: Optional[Any] = None, verbose: bool = False) -> bool:
    """
    Run the full Postoffice startup sequence.

    Initializes:
    1. Password system configuration
    2. Encryption key validation
    3. Database schema check (if args provided)

    Args:
        args: Optional bbsengine6 args object for database checks
        verbose: If True, show debug messages

    Returns:
        True if startup successful, False otherwise
    """
    if verbose:
        echo("Starting Postoffice password system...", level="debug")

    # Initialize password system
    if not initialize_password_system(verbose=verbose):
        return False

    # Check database schema if args provided
    if args:
        if not check_database_schema(args, verbose=verbose):
            if verbose:
                echo(
                    "WARNING: Database schema check failed (non-fatal)"
                )

    if verbose:
        echo("✓ Postoffice startup complete", level="debug")
    return True


def check_key_setup(verbose: bool = True) -> bool:
    """
    Check if encryption key is properly set up.

    Args:
        verbose: If True, show detailed output

    Returns:
        True if key is set up, False otherwise
    """
    echo("Checking encryption key setup...")
    echo()

    # Check environment variable
    env_key = os.environ.get("POSTOFFICE_PASSWORD_KEY")
    if env_key:
        echo("✓ POSTOFFICE_PASSWORD_KEY environment variable is set")
    else:
        echo("✗ POSTOFFICE_PASSWORD_KEY environment variable not set")

    # Check system file
    system_key_file = "/etc/postoffice/password.key"
    if os.path.exists(system_key_file):
        stat_info = os.stat(system_key_file)
        mode_octal = oct(stat_info.st_mode & 0o777)
        if stat_info.st_mode & 0o077:
            echo(
                f"✗ {system_key_file} exists but has insecure permissions: {mode_octal}"
            )
        else:
            echo(f"✓ {system_key_file} exists with secure permissions: {mode_octal}")
    else:
        echo(f"✗ {system_key_file} does not exist")

    # Check user file
    user_key_file = os.path.expanduser("~/.postoffice/password.key")
    if os.path.exists(user_key_file):
        stat_info = os.stat(user_key_file)
        mode_octal = oct(stat_info.st_mode & 0o777)
        if stat_info.st_mode & 0o077:
            echo(
                f"✗ {user_key_file} exists but has insecure permissions: {mode_octal}"
            )
        else:
            echo(f"✓ {user_key_file} exists with secure permissions: {mode_octal}")
    else:
        echo(f"✗ {user_key_file} does not exist")

    echo()

    # Check if key can be loaded
    key = get_encryption_key()
    if key:
        echo("✓ Encryption key successfully loaded")
        return True
    else:
        echo("✗ Could not load encryption key from any source")
        show_key_setup_help()
        return False


def _cli_main():
    """Main entry point for command-line usage."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Postoffice password system startup and configuration",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m postoffice.startup --check         Check if key is set up
  python -m postoffice.startup --generate      Generate a new key
  python -m postoffice.startup --install       Install to /etc/postoffice/
  python -m postoffice.startup --init          Full initialization
"""
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help="Check if encryption key is properly set up"
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Generate a new encryption key"
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install encryption key to /etc/postoffice/password.key"
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Full password system initialization"
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show verbose output"
    )

    args = parser.parse_args()

    # Default action if no flags
    if not (args.check or args.generate or args.install or args.init):
        args.check = True

    # Check setup
    if args.check:
        success = check_key_setup(verbose=args.verbose)
        sys.exit(0 if success else 1)

    # Generate new key
    if args.generate:
        echo("Generating new encryption key...", level="debug")
        key = os.urandom(32)
        key_b64 = base64.b64encode(key).decode()
        echo()
        echo("New encryption key (base64 encoded):", level="debug")
        echo(key_b64)
        echo()
        echo("To use this key, run one of:", level="debug")
        echo()
        echo("Option 1 - Environment variable (development):", level="debug")
        echo(f'export POSTOFFICE_PASSWORD_KEY="{key_b64}"', level="debug")
        echo()
        echo("Option 2 - System file (production):", level="debug")
        echo(
            f'echo "{key_b64}" | sudo tee /etc/postoffice/password.key',
            level="debug"
        )
        echo("sudo chmod 600 /etc/postoffice/password.key", level="debug")
        echo()
        sys.exit(0)

    # Install to system
    if args.install:
        try:
            import subprocess

            key = os.urandom(32)
            key_b64 = base64.b64encode(key).decode()

            echo(
                "Installing encryption key to /etc/postoffice/password.key...",
                level="debug"
            )

            # Create directory
            subprocess.run(
                ["sudo", "mkdir", "-p", "/etc/postoffice"],
                check=True,
                capture_output=True
            )

            # Write key
            subprocess.run(
                ["sudo", "tee", "/etc/postoffice/password.key"],
                input=key_b64.encode(),
                capture_output=True,
                check=True
            )

            # Set permissions
            subprocess.run(
                ["sudo", "chmod", "600", "/etc/postoffice/password.key"],
                check=True,
                capture_output=True
            )

            # Set ownership (optional, requires postoffice user)
            try:
                subprocess.run(
                    [
                        "sudo",
                        "chown",
                        "postoffice:postoffice",
                        "/etc/postoffice/password.key",
                    ],
                    check=True,
                    capture_output=True
                )
            except Exception:
                echo(
                    "Note: Could not set ownership to postoffice:postoffice"
                )

            echo(
                "✓ Encryption key installed to /etc/postoffice/password.key",
                level="debug"
            )
            echo("  Permissions set to 0600", level="debug")
            echo()
            echo("Verify installation with:", level="debug")
            echo("  python -m postoffice.startup --check", level="debug")
            sys.exit(0)
        except Exception as e:
            echo(f"✗ Failed to install key: {e}")
            sys.exit(1)

    # Full initialization
    if args.init:
        if startup(verbose=args.verbose):
            echo("✓ Password system initialization successful", level="debug")
            sys.exit(0)
        else:
            echo("✗ Password system initialization failed")
            sys.exit(1)


if __name__ == "__main__":
    _cli_main()


def init(args, **kwargs) -> bool:
    return True


def access(args, op, **kwargs) -> bool:
    return True


def buildargs(args, **kwargs):
    return None


def _grant_schema(conn, priv: str, role: str) -> None:
    """GRANT a schema privilege on postoffice, issued by the schema owner.

    The bbsengine6 schema-privilege helper runs as zoid6, which does not own a
    schema the connecting role created. The owner grants directly.
    """
    from psycopg import sql as pg_sql

    with conn.cursor() as cur:
        cur.execute(
            pg_sql.SQL("GRANT {} ON SCHEMA postoffice TO {}").format(
                pg_sql.SQL(priv), pg_sql.Identifier(role)
            )
        )


OWNER_OBJ_ROLE = "postoffice_obj"


def _ensure_owner_obj_role(args, conn) -> bool:
    """Create the NOLOGIN ``postoffice_obj`` owner role if it does not exist. Idempotent.

    Same attributes as bed_obj and casino_obj: NOSUPERUSER, NOCREATEDB, NOCREATEROLE,
    NOLOGIN, INHERIT.
    """
    from bbsengine6 import database, io

    io.echo(f"{{var:labelcolor}}role {{var:valuecolor}}{OWNER_OBJ_ROLE}{{var:labelcolor}}: ", end="")
    if database.rolexists(args, OWNER_OBJ_ROLE, conn=conn) is False:
        io.echo("create ", end="")
        if database.createrol(
            args,
            OWNER_OBJ_ROLE,
            conn=conn,
            superuser=False,
            login=False,
            inherit=True,
            createdb=False,
            createrole=False,
        ) is False:
            io.echo("fail", level="error")
            return False
    io.echo(" ok ", level="ok")
    return True


def _check_cyrus_sasl_role(args, conn) -> bool:
    """Role-existence guard used by install and startup; performs no DDL."""
    from bbsengine6 import database, io
    from postoffice.config import get_postoffice_sasl_database_role

    try:
        role = get_postoffice_sasl_database_role(required=True)
    except ValueError as exc:
        io.echo(f"Postoffice Cyrus DB role config is invalid: {exc}", level="error")
        return False
    if role is None:
        io.echo("Postoffice Cyrus DB role config is missing", level="error")
        return False

    if database.rolexists(args, role, conn=conn) is not True:
        io.echo(
            f"Postoffice requires PostgreSQL role {role}; run "
            "postoffice --install as a PostgreSQL superuser to create it",
            level="error",
        )
        return False
    return True


def verify_startup(args, **kwargs) -> bool:
    """Read-only startup check: Cyrus's PostgreSQL role must exist."""
    from bbsengine6 import database

    def _verify(conn) -> bool:
        return _check_cyrus_sasl_role(args, conn)

    conn = kwargs.get("conn")
    if conn is not None:
        return _verify(conn)

    pool = kwargs.get("pool")
    if pool is None:
        with database.context_pool(
            args, dbname=getattr(args, "databasename", None)
        ) as pool:
            with database.connect(args, pool=pool) as conn:
                return _verify(conn)
    with database.connect(args, pool=pool) as conn:
        return _verify(conn)


def _set_sasl_database_role_setting(conn) -> bool:
    """Set the validated configured role for the packaged grants migration."""
    from bbsengine6 import io

    from .config import get_postoffice_sasl_database_role

    try:
        role = get_postoffice_sasl_database_role(required=True)
    except ValueError as exc:
        io.echo(f"Postoffice Cyrus DB role config is invalid: {exc}", level="error")
        return False
    if role is None:
        io.echo("Postoffice Cyrus DB role config is missing", level="error")
        return False

    with conn.cursor() as cur:
        cur.execute(
            "SELECT set_config('postoffice.sasl_database_role', %s, true)",
            (role,),
        )
    return True


def _apply_cyrus_sasl_grants(args, conn) -> bool:
    """Set the configured role and run packaged grants SQL on every install."""
    if not _set_sasl_database_role_setting(conn):
        return False

    from bbsengine6 import database

    return database.importsql(
        args,
        "cyrus_sasl_grants.sql",
        conn=conn,
        package="postoffice",
    )


def _report_objects_status(args, conn) -> bool:
    """Report postoffice's object status from its shipped manifest. Read-only.

    Informational: a partial or not-installed status is printed, not fatal. zoid6's
    install is the step that refuses when postoffice is not installed.
    """
    import json
    from importlib import resources

    from bbsengine6 import io
    from bbsengine6.backend import objects

    try:
        text = resources.files("postoffice").joinpath("sql/objects.json").read_text(encoding="utf-8")
        manifest = objects.load_manifest(json.loads(text))
        report = objects.check_objects(args, manifest, conn=conn)
    except Exception as exc:  # noqa: BLE001 - reporting must never stop startup
        io.echo(f"postoffice object status unavailable: {exc}", level="error")
        return False
    total = len(manifest.objects)
    level = "ok" if report.status == objects.STATUS_INSTALLED else "error"
    io.echo(f"postoffice objects: {report.status} ({len(report.present)}/{total})", level=level)
    for obj in report.missing:
        io.echo(f"  missing: {obj.label()}", level="error")
    return report.status == objects.STATUS_INSTALLED


def startup_main(args, **kwargs) -> bool:
    from bbsengine6 import database, io

    def _work(conn):
        io.echo("running postoffice startup...")

        # Refuse before any schema/object DDL if the host-owned Cyrus SQL role
        # has not been installed yet.
        if not _check_cyrus_sasl_role(args, conn):
            return False
        # --- schema ---
        io.echo(f"{{var:labelcolor}}schema {{var:valuecolor}}postoffice{{var:labelcolor}}: ", end="")
        # The schema stays with zoid6 (the install's schema owner, as for casino).
        # zoid6 issues the schema grants below; postoffice_obj owns the objects only.
        if database.schemaexists(args, "postoffice", conn=conn) is False:
            try:
                with conn.cursor() as cur:
                    cur.execute("CREATE SCHEMA postoffice AUTHORIZATION zoid6")
            except Exception as e:
                io.echo(f"fail: {e}", level="error")
                return False
        io.echo(" ok ", level="ok")

        # --- owner role ---
        # postoffice_obj owns postoffice's tables, views and sequences. zoid6's owner step
        # transfers them to it; this step only makes sure the role exists first.
        if _ensure_owner_obj_role(args, conn) is False:
            io.echo("postoffice_obj owner role setup failed", level="error")
            return False

        # --- schema privs ---
        # bed connects as the ``bed`` role, so it needs usage too.
        for role in ("web", "term", "sysop", "bed"):
            _grant_schema(conn, "USAGE", role)
        _grant_schema(conn, "CREATE", "sysop")

        # --- classes in dependency order ---
        classes = (
            ("postoffice.__address", "mailbox.sql"),
            ("postoffice.shared_mailbox", "shared_mailbox.sql"),
            ("postoffice.sasl_password", "sasl_password.sql"),
            ("postoffice.virtual", "virtual.sql"),
            ("postoffice.__message", "message.sql"),
            ("postoffice.message_routing", "message_routing.sql"),
            ("postoffice.__mailbox", "mailbox_config.sql"),
            ("postoffice.mailbox", "mailbox_view.sql"),
            ("postoffice.member_mailbox_password", "member_mailbox_password.sql"),
            ("postoffice.__mailbox_member", "mailbox_member.sql"),
            ("postoffice.__mailbox_address", "mailbox_address.sql"),
            ("postoffice.mailbox_address", "mailbox_address_view.sql"),
        )

        failcount = 0
        for cls, sql in classes:
            io.echo(
                f"{{var:labelcolor}}class {{var:valuecolor}}{cls}{{var:labelcolor}}: ",
                end=""
            )
            if database.classexists(args, cls, conn=conn) is False:
                io.echo("import ", end="")
                if database.importsql(args, sql, conn=conn, package="postoffice") is False:
                    io.echo("fail")
                    failcount += 1
                else:
                    io.echo(" ok ", level="ok")
            else:
                io.echo("ok", level="ok")

        if failcount > 0:
            io.echo("postoffice startup failed")
            conn.rollback()
            return False

        io.echo("message type migration: ", end="")
        if database.importsql(
            args,
            "message_routing_type_migration.sql",
            conn=conn,
            package="postoffice",
        ) is False:
            io.echo("fail", level="error")
            conn.rollback()
            return False
        io.echo("ok", level="ok")

        io.echo("Cyrus SQL grants: ", end="")
        if not _apply_cyrus_sasl_grants(args, conn):
            io.echo("fail", level="error")
            conn.rollback()
            return False
        io.echo("ok", level="ok")

        if not _report_objects_status(args, conn):
            conn.rollback()
            return False
        io.echo("postoffice startup complete", level="ok")
        conn.commit()
        return True

    conn = kwargs.get("conn", None)
    if conn is None:
        pool = kwargs.get("pool", None)
        if pool is None:
            io.echo("postoffice.startup.startup_main: pool is None")
            return False
        with database.connect(args, pool=pool) as conn:
            return _work(conn)
    return _work(conn)


def main(args, **kwargs) -> bool:
    """Read-only bbsengine6 startup hook; installation is explicit.

    ``bbsengine6.module.run(args, "startup", package="postoffice")``
    dispatches here to verify the configured Cyrus PostgreSQL role. DDL is
    reserved for ``postoffice --install`` and ``startup_main``.
    """
    return verify_startup(args, **kwargs)


__all__ = [
    "get_encryption_key",
    "validate_encryption_key",
    "validate_password_config",
    "initialize_password_system",
    "check_database_schema",
    "startup",
    "check_key_setup",
    "init",
    "access",
    "buildargs",
    "startup_main",
    "verify_startup",
    "main",
]
