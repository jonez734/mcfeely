"""Explicit, superuser-gated Postoffice schema installation module."""

from __future__ import annotations

from typing import Any

from bbsengine6 import database, io
from bbsengine6.backend import checksuperuser

from . import startup


def init(args, **kwargs):
    return True


def access(args, op, **kwargs):
    return True


def buildargs(args, **kwargs):
    return None


def _configured_sasl_database_role() -> str | None:
    from .config import get_postoffice_sasl_database_role

    try:
        return get_postoffice_sasl_database_role(required=True)
    except ValueError as exc:
        io.echo(f"Postoffice Cyrus DB role config is invalid: {exc}", level="error")
        return None


def _verify_sasl_database_role(conn: Any, role: str) -> bool:
    """Require the SASL role to have only its intended peer-auth attributes."""
    with database.cursor(conn=conn) as cur:
        cur.execute(
            """
            SELECT r.rolcanlogin,
                   r.rolsuper,
                   r.rolcreatedb,
                   r.rolcreaterole,
                   r.rolinherit,
                   r.rolreplication,
                   r.rolbypassrls,
                   r.rolpassword IS NULL AS password_is_null,
                   NOT EXISTS (
                       SELECT 1 FROM pg_auth_members m
                       WHERE m.member = r.oid OR m.roleid = r.oid
                   ) AS has_no_memberships
              FROM pg_authid r
             WHERE r.rolname = %s
            """,
            (role,),
        )
        row = cur.fetchone()

    expected = {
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
    if row is None:
        io.echo(f"Postoffice PostgreSQL role {role} was not created", level="error")
        return False

    unsafe = [key for key, value in expected.items() if row.get(key) is not value]
    if unsafe:
        io.echo(
            f"Postoffice PostgreSQL role {role} has unsafe attributes "
            f"({', '.join(unsafe)}); audit and reconcile it manually",
            level="error",
        )
        return False
    return True


def _ensure_sasl_database_role(args: Any, conn: Any) -> bool:
    """Create the configured passwordless peer role if absent, then audit it."""
    role = _configured_sasl_database_role()
    if role is None:
        return False

    if database.rolexists(args, role, conn=conn) is False:
        io.echo(f"Creating Cyrus SQL peer role {role}...", end="")
        if database.createrol(
            args,
            role,
            conn=conn,
            login=True,
            superuser=False,
            createdb=False,
            createrole=False,
            inherit=False,
            replication=False,
        ) is not True:
            io.echo("failed", level="error")
            return False
        io.echo("created", level="ok")

    return _verify_sasl_database_role(conn, role)


def _check_engine_account_expiry_column(conn: Any) -> bool:
    """Require the BBS Engine migration used by Cyrus's approved/expiry gate."""
    with database.cursor(conn=conn) as cur:
        cur.execute(
            """
            SELECT to_regclass('engine.__member') IS NOT NULL AS has_member_table,
                   to_regprocedure('engine.member_is_approved(text)') IS NOT NULL
                       AS has_member_approval_helper,
                   to_regprocedure('engine.member_is_sysop(text)') IS NOT NULL
                       AS has_member_sysop_helper,
                   CASE WHEN EXISTS (
                       SELECT 1
                         FROM information_schema.columns
                        WHERE table_schema = 'engine'
                          AND table_name = 'member'
                          AND column_name = 'moniker'
                   ) THEN has_column_privilege(
                       'zoid6', 'engine.member', 'moniker', 'SELECT'
                   ) ELSE false END AS zoid6_can_read_member_moniker,
                   EXISTS (
                       SELECT 1
                         FROM information_schema.columns
                        WHERE table_schema = 'engine'
                          AND table_name = '__member'
                          AND column_name = 'accountexpires'
                   ) AS has_accountexpires
            """
        )
        row = cur.fetchone()

    if row is None or row.get("has_member_table") is not True:
        io.echo(
            "Postoffice --install requires the BBS Engine table engine.__member; "
            "install the BBS Engine schema first",
            level="error",
        )
        return False
    if row.get("has_accountexpires") is not True:
        io.echo(
            "Postoffice Cyrus auth requires engine.__member.accountexpires; "
            "apply BBS Engine migration sql/008_add_member_accountexpires.sql "
            "to this database before postoffice --install",
            level="error",
        )
        return False
    if row.get("has_member_approval_helper") is not True:
        io.echo(
            "Postoffice Cyrus auth requires engine.member_is_approved(text); "
            "deploy the updated bbsengine6 package and run bbsengine6 startup first",
            level="error",
        )
        return False
    if row.get("has_member_sysop_helper") is not True:
        io.echo(
            "Postoffice member authorization requires engine.member_is_sysop(text); "
            "deploy the updated bbsengine6 package and run bbsengine6 --install",
            level="error",
        )
        return False
    if row.get("zoid6_can_read_member_moniker") is not True:
        io.echo(
            "BBS Engine approval helper owner zoid6 needs SELECT (moniker) "
            "on engine.member; run updated bbsengine6 stage-one startup",
            level="error",
        )
        return False
    return True


def _install_with_connection(args: Any, conn: Any) -> bool:
    if checksuperuser.main(args, conn=conn) is not True:
        io.echo("postoffice --install: connecting role is not a superuser", level="error")
        return False

    if _check_engine_account_expiry_column(conn) is not True:
        return False

    # Create or validate the host-owned peer role before any Postoffice schema DDL.
    if _ensure_sasl_database_role(args, conn) is not True:
        return False
    if startup.startup_main(args, conn=conn) is not True:
        io.echo("postoffice --install failed", level="error")
        return False
    if startup.verify_startup(args, conn=conn) is not True:
        io.echo("postoffice --install failed: cyrus_sasl role check failed", level="error")
        return False

    io.echo("postoffice --install complete", level="ok")
    return True


def main(args, **kwargs):
    """Install the Postoffice schema using ``bbsengine6.module.run()``."""
    conn = kwargs.get("conn")
    if conn is not None:
        return _install_with_connection(args, conn)

    pool = kwargs.get("pool")
    if pool is None:
        pool = database.getpool(args, dbname=getattr(args, "databasename", None))
    with database.connect(args, pool=pool) as conn:
        return _install_with_connection(args, conn)
