# tui/password_manager.py
# Text User Interface for managing member and shared mailbox passwords

from typing import Any
from bbsengine6.io import echo, inputstring, inputboolean
from bbsengine6.menu_next import MenuOption
from bbsengine6.util import inputpassword
from .. import member_password, shared_mailbox_password
from .menu import read_line_menu


class PasswordManager:
    """Interactive TUI for password management."""

    def __init__(self, args: Any):
        self.args = args
        self.current_user = getattr(args, "loginid", None)
        self.is_sysop = getattr(args, "issuperuser", False)

    def run(self) -> int:
        """Main TUI loop. Returns exit code."""
        if not self.current_user:
            echo("Error: Could not determine current user", level="error")
            return 1

        while True:
            echo("")
            echo("=== Password Manager ===", level="info")
            echo(f"User: {self.current_user}")
            if self.is_sysop:
                echo("Mode: Administrator", level="info")
            echo("")

            try:
                if self.is_sysop:
                    self._show_sysop_menu()
                    options = (
                        MenuOption("a", "Set personal password", aliases=("1a",)),
                        MenuOption("b", "View personal password status", aliases=("1b",)),
                        MenuOption("c", "Delete personal password", aliases=("1c",)),
                        MenuOption("d", "Set shared mailbox password", aliases=("2a",)),
                        MenuOption("e", "View shared mailbox passwords", aliases=("2b",)),
                        MenuOption("f", "Delete shared mailbox password", aliases=("2c",)),
                        MenuOption("x", "Quit", aliases=("q", "quit", "exit")),
                    )
                    help_text = "Type a-f for an action or x to quit; legacy aliases 1a-1c and 2a-2c also work"
                else:
                    self._show_member_menu()
                    options = (
                        MenuOption("a", "Set inbound password", aliases=("1a", "inbound")),
                        MenuOption("b", "Set outbound password", aliases=("1b", "outbound")),
                        MenuOption("c", "View personal password status", aliases=("1c", "status")),
                        MenuOption("d", "Delete inbound password", aliases=("1d",)),
                        MenuOption("e", "Delete outbound password", aliases=("1e",)),
                        MenuOption("f", "Set shared mailbox password", aliases=("2a",)),
                        MenuOption("g", "View shared mailbox passwords", aliases=("2b",)),
                        MenuOption("h", "Delete shared mailbox password", aliases=("2c",)),
                        MenuOption("x", "Quit", aliases=("q", "quit", "exit")),
                    )
                    help_text = "Type a-h for an action or x to quit; legacy aliases 1a-1e and 2a-2c also work"

                choice = read_line_menu(
                    self.args,
                    "Password manager> ",
                    options,
                    help=help_text,
                )
            except (EOFError, KeyboardInterrupt):
                echo("", level="info")
                echo("Goodbye!", level="info")
                return 0

            if choice.key == "x":
                echo("Goodbye!", level="info")
                return 0

            self._handle_choice(choice.key)

    def _show_member_menu(self) -> None:
        """Show member password management menu."""
        echo("Personal account passwords:")
        echo("  a/1a. Set inbound password")
        echo("  b/1b. Set outbound password")
        echo("  c/1c. View password status")
        echo("  d/1d. Delete inbound password")
        echo("  e/1e. Delete outbound password")
        echo("")
        echo("Shared mailbox passwords:")
        echo("  f/2a. Set password for a mailbox")
        echo("  g/2b. View passwords for a mailbox")
        echo("  h/2c. Delete password for a mailbox")
        echo("  x/q. Quit")
        echo("")

    def _show_sysop_menu(self) -> None:
        """Show sysop password management menu."""
        echo("Personal account passwords:")
        echo("  a/1a. Set password for any member")
        echo("  b/1b. View password status for any member")
        echo("  c/1c. Delete password for any member")
        echo("")
        echo("Shared mailbox passwords:")
        echo("  d/2a. Set password for any member on any mailbox")
        echo("  e/2b. View passwords for any member on any mailbox")
        echo("  f/2c. Delete password for any member on any mailbox")
        echo("  x/q. Quit")
        echo("")

    def _handle_choice(self, choice: str) -> None:
        """Handle user menu choice."""
        if self.is_sysop:
            if choice == "a":
                self._set_personal_password(self._choose_password_type())
            elif choice == "b":
                self._view_personal_passwords()
            elif choice == "c":
                self._delete_personal_password(self._choose_password_type())
            elif choice == "d":
                self._set_shared_mailbox_password()
            elif choice == "e":
                self._view_shared_mailbox_passwords()
            elif choice == "f":
                self._delete_shared_mailbox_password()
            else:
                echo("Invalid choice", level="error")
            return

        if choice == "a":
            self._set_personal_password("inbound")
        elif choice == "b":
            self._set_personal_password("outbound")
        elif choice == "c":
            self._view_personal_passwords()
        elif choice == "d":
            self._delete_personal_password("inbound")
        elif choice == "e":
            self._delete_personal_password("outbound")
        elif choice == "f":
            self._set_shared_mailbox_password()
        elif choice == "g":
            self._view_shared_mailbox_passwords()
        elif choice == "h":
            self._delete_shared_mailbox_password()
        else:
            echo("Invalid choice", level="error")

    def _choose_password_type(self) -> str:
        echo("Password type: (i)nbound, (o)utbound")
        choice = read_line_menu(
            self.args,
            "Password type: ",
            (
                MenuOption("i", "Inbound", aliases=("inbound",)),
                MenuOption("o", "Outbound", aliases=("outbound",)),
            ),
            default="i",
            help="Choose inbound (i) or outbound (o)",
        )
        return "inbound" if choice.key == "i" else "outbound"

    def _set_personal_password(self, password_type: str) -> None:
        """Set personal account password."""
        if self.is_sysop:
            member = (inputstring("Enter member moniker to manage: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        password = inputpassword(f"Enter {password_type} password: ")
        if not password:
            echo("Password cannot be empty", level="error")
            return

        confirm = inputpassword(f"Confirm {password_type} password: ")
        if password != confirm:
            echo("Passwords do not match", level="error")
            return

        assert self.current_user is not None
        if member_password.set_personal_password(
            self.args, member, password_type, password, self.current_user
        ):
            echo(
                f"✓ {password_type.capitalize()} password set for {member}",
                level="info",
            )
        else:
            echo(f"✗ Failed to set {password_type} password", level="error")

    def _view_personal_passwords(self) -> None:
        """View personal account password status."""
        if self.is_sysop:
            member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        assert self.current_user is not None
        passwords = member_password.list_personal_passwords(
            self.args, member, self.current_user
        )

        if not passwords:
            echo(f"No passwords found for {member}", level="info")
            return

        echo(f"Password status for {member}:", level="info")
        for pwd_type, info in passwords.items():
            status = "✓ Set" if info["exists"] else "✗ Not set"
            echo(f"  {pwd_type.capitalize()}: {status}")

    def _delete_personal_password(self, password_type: str) -> None:
        """Delete personal account password."""
        if self.is_sysop:
            member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        confirm = inputboolean(
            f"Delete {password_type} password for {member}? [Y/N]: ", default="N"
        )
        if not confirm:
            echo("Cancelled", level="info")
            return

        assert self.current_user is not None
        if member_password.delete_personal_password(
            self.args, member, password_type, self.current_user
        ):
            echo(
                f"✓ {password_type.capitalize()} password deleted for {member}",
                level="info",
            )
        else:
            echo(f"✗ Failed to delete {password_type} password", level="error")

    def _set_shared_mailbox_password(self) -> None:
        """Set password for member on shared mailbox."""
        try:
            mailbox_id = int(
                (inputstring("Enter mailbox ID: ", args=self.args) or "").strip()
            )
        except ValueError:
            echo("Invalid mailbox ID", level="error")
            return

        password_type = self._choose_password_type()

        if self.is_sysop:
            member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        password = inputpassword(f"Enter {password_type} password: ")
        if not password:
            echo("Password cannot be empty", level="error")
            return

        confirm = inputpassword(f"Confirm {password_type} password: ")
        if password != confirm:
            echo("Passwords do not match", level="error")
            return

        assert self.current_user is not None
        if shared_mailbox_password.set_shared_mailbox_password(
            self.args, mailbox_id, member, password_type, password, self.current_user
        ):
            echo(f"✓ Password set for {member} on mailbox {mailbox_id}", level="info")
        else:
            echo("✗ Failed to set password", level="error")

    def _view_shared_mailbox_passwords(self) -> None:
        """View passwords for member on shared mailbox."""
        try:
            mailbox_id = int(
                (inputstring("Enter mailbox ID: ", args=self.args) or "").strip()
            )
        except ValueError:
            echo("Invalid mailbox ID", level="error")
            return

        if self.is_sysop:
            member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        assert self.current_user is not None
        passwords = shared_mailbox_password.list_shared_mailbox_passwords(
            self.args, mailbox_id, member, self.current_user
        )

        if not passwords:
            echo("No passwords found", level="info")
            return

        echo(f"Password status for {member} on mailbox {mailbox_id}:", level="info")
        for pwd_type, info in passwords.items():
            status = "✓ Set" if info["exists"] else "✗ Not set"
            details = ""
            if info["exists"]:
                details = f" (set by {info.get('set_by', '?')})"
            echo(f"  {pwd_type.capitalize()}: {status}{details}")

    def _delete_shared_mailbox_password(self) -> None:
        """Delete password for member on shared mailbox."""
        try:
            mailbox_id = int(
                (inputstring("Enter mailbox ID: ", args=self.args) or "").strip()
            )
        except ValueError:
            echo("Invalid mailbox ID", level="error")
            return

        password_type = self._choose_password_type()

        if self.is_sysop:
            member = (inputstring("Enter member moniker: ", args=self.args) or "").strip()
        else:
            member = self.current_user

        if not member:
            echo("Invalid member moniker", level="error")
            return

        confirm = inputboolean(
            f"Delete {password_type} password for {member}? [Y/N]: ", default="N"
        )
        if not confirm:
            echo("Cancelled", level="info")
            return

        assert self.current_user is not None
        if shared_mailbox_password.delete_shared_mailbox_password(
            self.args, mailbox_id, member, password_type, self.current_user
        ):
            echo(
                f"✓ Password deleted for {member} on mailbox {mailbox_id}", level="info"
            )
        else:
            echo("✗ Failed to delete password", level="error")


__all__ = ["PasswordManager"]
