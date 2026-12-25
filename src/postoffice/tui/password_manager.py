# tui/password_manager.py
# Text User Interface for managing member and shared mailbox passwords

from typing import Any
from bbsengine6.io import echo, inputstring, inputboolean
from bbsengine6.menu_next import MenuOption
from bbsengine6.util import inputpassword
from .. import member_password, shared_mailbox_password
from .menu import read_key_menu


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
                    options = (
                        MenuOption("a", "Set personal password"),
                        MenuOption("b", "View personal password status"),
                        MenuOption("c", "Delete personal password"),
                        MenuOption("d", "Set shared mailbox password"),
                        MenuOption("e", "View shared mailbox passwords"),
                        MenuOption("f", "Delete shared mailbox password"),
                        MenuOption("x", "Quit", aliases=("q",)),
                    )
                    title = "Sysop Password Manager"
                else:
                    options = (
                        MenuOption("a", "Set inbound password"),
                        MenuOption("b", "Set outbound password"),
                        MenuOption("c", "View personal password status"),
                        MenuOption("d", "Delete inbound password"),
                        MenuOption("e", "Delete outbound password"),
                        MenuOption("f", "Set shared mailbox password"),
                        MenuOption("g", "View shared mailbox passwords"),
                        MenuOption("h", "Delete shared mailbox password"),
                        MenuOption("x", "Quit", aliases=("q",)),
                    )
                    title = "Password Manager"

                choice = read_key_menu(
                    self.args,
                    "Password manager> ",
                    options,
                    title=title,
                )
            except (EOFError, KeyboardInterrupt):
                echo("", level="info")
                echo("Goodbye!", level="info")
                return 0

            if choice.key == "x":
                echo("Goodbye!", level="info")
                return 0

            self._handle_choice(choice.key)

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
        choice = read_key_menu(
            self.args,
            "Password type: ",
            (
                MenuOption("i", "Inbound"),
                MenuOption("o", "Outbound"),
            ),
            default="i",
            title="Password Type",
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
