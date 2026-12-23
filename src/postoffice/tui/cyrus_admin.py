# tui/cyrus_admin.py
# Text User Interface for managing Cyrus IMAP accounts and shared mailboxes

from typing import Any
from bbsengine6.io import echo, inputstring, inputboolean
from bbsengine6.io.echo import echo_traceback
from bbsengine6.menu_next import MenuOption
from bbsengine6.util import inputpassword, heading
from bbsengine6 import database
from .. import member_password, shared_mailbox_password
from ..dates import format_datestamp
from .menu import read_line_menu, read_listbox_items


DEFAULT_EMAIL_DOMAIN = "local"


class CyrusAdmin:
    """Interactive TUI for Cyrus IMAP administration."""

    def __init__(self, args: Any):
        self.args = args
        self.current_user = getattr(args, "loginid", None)
        self.is_sysop = getattr(args, "issuperuser", False)
        self.pool = database.getpool(self.args)

    def run(self) -> int:
        """Main TUI loop. Returns exit code."""
        if not self.current_user:
            echo("Error: Could not determine current user", level="error")
            return 1

        if not self.is_sysop:
            echo(
                "Error: Only administrators can access account management",
                level="error",
            )
            return 1

        while True:
            echo("")
            heading("Cyrus Account Management")
            echo(f"Administrator: {self.current_user}")
            echo("")

            menu_help = (
                "(a)ccounts, (c)reate account, (s)hared mailboxes, "
                "(m)anage mailbox, e(x)it"
            )
            echo(menu_help)
            choice = read_line_menu(
                self.args,
                "Choose action: ",
                (
                    MenuOption("a", "List accounts", aliases=("accounts", "list")),
                    MenuOption("c", "Create account", aliases=("create",)),
                    MenuOption("s", "List shared mailboxes", aliases=("shared",)),
                    MenuOption("m", "Manage shared mailbox", aliases=("manage",)),
                    MenuOption("x", "Exit", aliases=("q", "quit", "exit")),
                ),
                default="m",
                help=menu_help,
            )

            if choice.key == "x":
                echo("Goodbye!")
                return 0
            elif choice.key == "a":
                self._list_accounts()
            elif choice.key == "c":
                self._create_account()
            elif choice.key == "s":
                self._list_shared_mailboxes()
            elif choice.key == "m":
                self._manage_shared_mailbox()

    def _list_accounts(self) -> None:
        """List all user accounts with details."""
        echo("")
        heading("User Accounts")

        sql = "SELECT moniker, datecreated FROM engine.__member ORDER BY moniker"

        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchall()

                    if not rows:
                        echo("No accounts found")
                        return

                    echo(f"Found {len(rows)} account(s):")
                    echo("")

                    for row in rows:
                        moniker = row["moniker"]
                        datecreated = row["datecreated"]
                        echo(
                            f"  • {moniker} (created: "
                            f"{format_datestamp(datecreated) or 'unknown'})"
                        )

                    echo("")
                    echo(f"Total: {len(rows)} account(s)")

        except Exception:
            echo_traceback("Error listing accounts")

    def _create_account(self) -> None:
        """Create a new user account."""
        echo("")
        heading("Create New Account")

        moniker = (inputstring("Enter moniker for new account: ", args=self.args) or "").strip()
        if not moniker:
            echo("Moniker cannot be empty", level="error")
            return

        # Check if account already exists
        sql = "SELECT moniker FROM engine.__member WHERE moniker = %s"
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (moniker,))
                    if cur.rowcount > 0:
                        echo(f"Account '{moniker}' already exists", level="error")
                        return
        except Exception:
            echo_traceback("Error checking account existence")
            return

        # Get inbound password
        inbound_pwd = inputpassword("Enter inbound (IMAP) password: ")
        if not inbound_pwd:
            echo("Password cannot be empty", level="error")
            return

        confirm = inputpassword("Confirm inbound password: ")
        if inbound_pwd != confirm:
            echo("Passwords do not match", level="error")
            return

        # Create account in database
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    sql = """
                        INSERT INTO engine.__member (moniker, email, datecreated, dateupdated)
                        VALUES (%s, %s, NOW(), NOW())
                    """
                    cur.execute(sql, (moniker, f"{moniker}@{DEFAULT_EMAIL_DOMAIN}"))

            echo(f"✓ Account '{moniker}' created")

            # Set inbound password
            assert self.current_user is not None
            if member_password.set_personal_password(
                self.args, moniker, "inbound", inbound_pwd, self.current_user
            ):
                echo("✓ Inbound password set")
            else:
                echo("⚠ Failed to set inbound password", level="error")

            # Optionally set outbound password
            set_outbound = inputboolean(
                "Set outbound (SMTP) password? [Y/N]: ", default="N"
            )
            if set_outbound:
                outbound_pwd = inputpassword("Enter outbound password: ")
                if not outbound_pwd:
                    echo("Password cannot be empty", level="error")
                    return

                confirm = inputpassword("Confirm outbound password: ")
                if outbound_pwd != confirm:
                    echo("Passwords do not match", level="error")
                    return

                assert self.current_user is not None
                if member_password.set_personal_password(
                    self.args, moniker, "outbound", outbound_pwd, self.current_user
                ):
                    echo("✓ Outbound password set")
                else:
                    echo("✗ Failed to set outbound password", level="error")

            echo("")
            echo(f"✓ Account '{moniker}' created successfully")

        except Exception:
            echo_traceback("Error creating account")

    def _list_shared_mailboxes(self) -> None:
        """List all shared mailboxes with details."""
        echo("")
        heading("Shared Mailboxes")

        sql = (
            "SELECT id, name, datecreated FROM postoffice.shared_mailbox ORDER BY name"
        )

        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchall()

                    if not rows:
                        echo("No shared mailboxes found")
                        return

                    echo(f"Found {len(rows)} mailbox(es):")
                    echo("")

                    for row in rows:
                        mailbox_id = row["id"]
                        name = row["name"]

                        # Count members with access
                        member_sql = """
                            SELECT COUNT(DISTINCT member_moniker) as member_count
                            FROM postoffice.member_mailbox_password
                            WHERE mailbox_id = %s
                        """
                        cur.execute(member_sql, (mailbox_id,))
                        member_count = cur.fetchone()["member_count"]

                        created = format_datestamp(row["datecreated"]) or "unknown"
                        echo(
                            f"  • {name} (ID: {mailbox_id}, members: {member_count}, "
                            f"created: {created})"
                        )

                    echo("")
                    echo(f"Total: {len(rows)} mailbox(es)")

        except Exception:
            echo_traceback("Error listing shared mailboxes")

    def _manage_shared_mailbox(self) -> None:
        """Manage a specific shared mailbox."""
        echo("")
        heading("Manage Shared Mailbox")

        # Select a mailbox by its visible name instead of requiring a numeric ID.
        list_sql = "SELECT id, name FROM postoffice.shared_mailbox ORDER BY name"
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(list_sql)
                    rows = cur.fetchall()
        except Exception:
            echo_traceback("Error listing shared mailboxes")
            return

        if not rows:
            echo("No shared mailboxes found", level="error")
            return

        mailbox = read_listbox_items(
            self.args,
            title="Shared Mailboxes",
            prompt="Select mailbox: ",
            entries=[
                (f"{row['name']} (ID: {row['id']})", row)
                for row in rows
            ],
        )
        if not mailbox:
            return
        mailbox_id = mailbox["id"]

        # Verify mailbox exists and get details
        sql = "SELECT id, name FROM postoffice.shared_mailbox WHERE id = %s"
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (mailbox_id,))
                    if cur.rowcount == 0:
                        echo(f"Mailbox ID {mailbox_id} not found", level="error")
                        return
                    mailbox = cur.fetchone()
                    mailbox_name = mailbox["name"]
        except Exception:
            echo_traceback("Error retrieving mailbox")
            return

        echo(f"Mailbox: {mailbox_name} (ID: {mailbox_id})")
        echo("")

        while True:
            menu_help = "(v)iew members, (c)reate mailbox, (s)et password, (b)ack, e(x)it"
            echo(menu_help)
            choice = read_line_menu(
                self.args,
                "Choose action: ",
                (
                    MenuOption("v", "View members", aliases=("view",)),
                    MenuOption("c", "Create shared mailbox", aliases=("create",)),
                    MenuOption("s", "Set password", aliases=("password",)),
                    MenuOption("b", "Back", aliases=("back",)),
                    MenuOption("x", "Exit submenu", aliases=("q", "quit", "exit")),
                ),
                default="v",
                help=menu_help,
            )

            if choice.key in {"x", "b"}:
                return
            elif choice.key == "v":
                self._view_mailbox_members(mailbox_id, mailbox_name)
            elif choice.key == "c":
                self._create_shared_mailbox()
                return  # Return to main menu after creating
            elif choice.key == "s":
                self._set_shared_mailbox_password(mailbox_id, mailbox_name)

    def _view_mailbox_members(self, mailbox_id: int, mailbox_name: str) -> None:
        """View members with access to a shared mailbox."""
        echo("")
        echo(f"=== Members of {mailbox_name} ===")

        sql = """
            SELECT DISTINCT member_moniker
            FROM postoffice.member_mailbox_password
            WHERE mailbox_id = %s
            ORDER BY member_moniker
        """

        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (mailbox_id,))
                    rows = cur.fetchall()

                    if not rows:
                        echo("No members have access to this mailbox")
                        return

                    echo("Members with access:")
                    for row in rows:
                        member = row["member_moniker"]
                        echo(f"  • {member}")

        except Exception:
            echo_traceback("Error listing mailbox members")

    def _create_shared_mailbox(self) -> None:
        """Create a new shared mailbox."""
        echo("")
        heading("Create Shared Mailbox")

        name = (inputstring("Enter name for shared mailbox: ", args=self.args) or "").strip()
        if not name:
            echo("Name cannot be empty", level="error")
            return

        # Verify unique name
        sql = "SELECT id FROM postoffice.shared_mailbox WHERE name = %s"
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (name,))
                    if cur.rowcount > 0:
                        echo(f"Mailbox '{name}' already exists", level="error")
                        return

                    # Create the mailbox
                    insert_sql = """
                        INSERT INTO postoffice.shared_mailbox (name, createdbymoniker, datecreated, dateupdated)
                        VALUES (%s, %s, NOW(), NOW())
                    """
                    cur.execute(insert_sql, (name, self.current_user))

            echo(f"✓ Shared mailbox '{name}' created")

        except Exception:
            echo_traceback("Error creating shared mailbox")

    def _set_shared_mailbox_password(self, mailbox_id: int, mailbox_name: str) -> None:
        """Set password for a member on a shared mailbox."""
        echo("")
        echo(f"=== Set Password for {mailbox_name} ===")

        member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        if not member:
            echo("Member moniker cannot be empty", level="error")
            return

        # Verify member exists
        sql = "SELECT moniker FROM engine.__member WHERE moniker = %s"
        try:
            with database.connect(self.args, pool=self.pool) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (member,))
                    if cur.rowcount == 0:
                        echo(f"Member '{member}' not found", level="error")
                        return
        except Exception:
            echo_traceback("Error verifying member")
            return

        # Ask which password type(s)
        echo("Set which password? (i)nbound, (o)utbound, (b)oth")
        pwd_type = read_line_menu(
            self.args,
            "Set which password? ",
            (
                MenuOption("i", "Inbound", aliases=("inbound",)),
                MenuOption("o", "Outbound", aliases=("outbound",)),
                MenuOption("b", "Both", aliases=("both",)),
            ),
            default="i",
            help="(i)nbound, (o)utbound, (b)oth",
        ).key

        password_types = []
        if pwd_type in ("i", "b"):
            password_types.append("inbound")
        if pwd_type in ("o", "b"):
            password_types.append("outbound")

        for ptype in password_types:
            password = inputpassword(f"Enter {ptype} password: ")
            if not password:
                echo(f"{ptype.capitalize()} password cannot be empty", level="error")
                continue

            confirm = inputpassword(f"Confirm {ptype} password: ")
            if password != confirm:
                echo(f"{ptype.capitalize()} passwords do not match", level="error")
                continue

            assert self.current_user is not None
            if shared_mailbox_password.set_shared_mailbox_password(
                self.args,
                mailbox_id,
                member,
                ptype,
                password,
                self.current_user,
            ):
                echo(f"✓ {ptype.capitalize()} password set for {member}")
            else:
                echo(f"✗ Failed to set {ptype} password", level="error")


def run(args: Any, current_user=None, pool=None) -> int:
    """Module-level entry point for the Cyrus admin TUI.

    Wraps :class:`CyrusAdmin` so callers (e.g. ``postoffice.__main__``)
    can invoke ``from .tui.cyrus_admin import run`` and call
    ``run(args, current_user, pool=pool)`` uniformly. The legacy
    signature accepted ``(args, current_user, pool)``; the current
    :class:`CyrusAdmin` takes only ``args`` and pulls ``loginid`` /
    ``issuperuser`` from the namespace.
    """
    if current_user is not None:
        args.loginid = current_user
    return CyrusAdmin(args).run()
