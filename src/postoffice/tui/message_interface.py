# tui/message_interface.py
# Text User Interface for reading and managing postoffice messages

import unicodedata
from typing import Any, List, Dict, Optional
from bbsengine6.io import echo
from bbsengine6.io.getch import getch_str as getch
from bbsengine6.menu_next import MenuOption, read_menu
from ..dates import format_datestamp
from ..domain import PostofficeDomain
from ..requests import (
    ClaimMessageRequest,
    ListMailboxesRequest,
    ListMessagesRequest,
    ReadMessageRequest,
    UnclaimMessageRequest,
)


class MessageInterface:
    """Interactive TUI for reading and managing IMAP messages."""

    def __init__(self, args: Any, *, domain: Optional[PostofficeDomain] = None):
        self.args = args
        self.current_user = getattr(args, "loginid", None)
        self.is_sysop = getattr(args, "issuperuser", False)
        self.messages: List[Dict[str, Any]] = []
        self.current_mailbox = getattr(args, "imapmailbox", None) or "INBOX"
        self.uidvalidity: Optional[int] = None
        self.domain = domain or PostofficeDomain(args)
        self._event_subscription = self.domain.subscribe()

    def run(self) -> int:
        """Main TUI loop. Returns exit code."""
        if not self.current_user:
            echo("Error: Could not determine current user", level="error")
            return 1

        while True:
            echo("")
            echo("=== Postoffice ===", level="info")
            echo(f"User: {self.current_user}")
            echo("")
            command = read_menu(
                "postoffice> ",
                (
                    MenuOption("l", "List messages", aliases=("list", "messages")),
                    MenuOption("x", "Exit", aliases=("q", "quit", "exit")),
                ),
                mode="line",
                default="l",
                help="Commands: list (or l), quit (or x)",
            )
            if command.key.lower() == "l":
                self._list_messages()
            elif command.key.lower() == "x":
                echo("Goodbye!")
                return 0

    def _list_messages(self) -> None:
        """List member-visible mailboxes and messages through the seam."""
        result = self.domain.request(
            ListMailboxesRequest(moniker=self.current_user)
        )
        self._display_domain_events()
        if not result.ok:
            return
        names = [entry["name"] for entry in result.data.get("mailboxes", [])]
        if "INBOX" not in names:
            names.insert(0, "INBOX")
        mailbox = self._choose_mailbox(names)
        if mailbox is None:
            return
        self.current_mailbox = mailbox
        result = self.domain.request(
            ListMessagesRequest(
                moniker=self.current_user,
                mailbox_name=mailbox,
                limit=200,
            )
        )
        self._display_domain_events()
        if not result.ok:
            self.messages = []
            return
        self.uidvalidity = result.data.get("uidvalidity")
        self.messages = list(result.data.get("messages", []))
        if not self.messages:
            echo("No messages found", level="info")
            return
        self._show_message_list()

    def _choose_mailbox(self, names: List[str]) -> Optional[str]:
        """Choose from mailbox names supplied by the Postoffice domain."""
        configured = getattr(self.args, "imapmailbox", None)
        if configured and configured in names:
            return configured
        if len(names) == 1:
            return names[0]
        selection = self._read_listbox_page(
            "Postoffice mailboxes",
            "Mailbox: ",
            [(_safe_email_text(name, escape_markup=True), name) for name in names],
        )
        return selection if isinstance(selection, str) else None

    def _show_message_list(self) -> None:
        """Display message list with cursor and handle commands."""
        if not self.messages:
            return

        while True:
            echo("")
            echo(f"=== Messages: {self.current_mailbox} ===", level="info")
            echo("Choose a message; n/p change pages; x exits.")
            echo("")
            entries = []
            for msg in self.messages:
                status = "[C] " if msg.get("claimed") else ""
                sender = _safe_email_text(msg["from"], escape_markup=True)[:24]
                subject = _safe_email_text(msg["subject"], escape_markup=True)[:60]
                label = f"{msg['uid']:>8} {status}{sender:<24} {subject}"
                entries.append((label, msg["uid"]))
            try:
                selected = self._read_listbox_page(
                    "Messages", "Message: ", entries
                )
            except Exception as exc:
                echo(f"Error in message list: {exc}", level="error")
                return
            if selected is None:
                return
            selected_msg = next(
                (msg for msg in self.messages if msg["uid"] == selected), None
            )
            if selected_msg is not None:
                self._message_detail(selected_msg)

    def _read_listbox_page(
        self, title: str, prompt: str, entries: List[tuple[str, Any]]
    ) -> Any:
        """Read paged options through menu_next's listbox mode."""
        keys = [key for key in "abcdefghijklmnopqrstuvwxyz" if key not in {"n", "p", "x"}]
        page_size = len(keys)
        page = 0
        while True:
            start = page * page_size
            current = entries[start : start + page_size]
            options = [
                MenuOption(
                    key,
                    label,
                    action=lambda _state, value=value: ("item", value),
                )
                for key, (label, value) in zip(keys, current)
            ]
            if page > 0:
                options.append(MenuOption("p", "Previous page", action=lambda _s: ("page", -1)))
            if start + page_size < len(entries):
                options.append(MenuOption("n", "Next page", action=lambda _s: ("page", 1)))
            options.append(MenuOption("x", "Cancel", action=lambda _s: ("cancel", None)))
            choice = read_menu(
                prompt,
                options,
                mode="listbox",
                listbox_args=self.args,
                listbox_title=title,
                default="x",
            )
            result = choice.result
            if not isinstance(result, tuple) or not result:
                return None
            if result[0] == "item":
                return result[1]
            if result[0] == "cancel":
                return None
            if result[0] == "page":
                page = max(0, min(page + int(result[1]), (len(entries) - 1) // page_size))

    def _message_detail(self, msg: Dict[str, Any]) -> None:
        """Read and display a bounded message through the Postoffice domain."""
        result = self.domain.request(
            ReadMessageRequest(
                moniker=self.current_user,
                mailbox_name=self.current_mailbox,
                uid=msg["uid"],
            )
        )
        self._display_domain_events()
        if not result.ok:
            return

        data = result.data
        echo("")
        echo("=== Message ===", level="info")
        echo(f"From: {_safe_email_text(data.get('from', 'Unknown'))}", literal=True)
        echo(f"Subject: {_safe_email_text(data.get('subject', '(no subject)'))}", literal=True)
        echo(f"Date: {format_datestamp(data.get('date')) or '(unknown)'}", literal=True)
        echo("")
        echo("---")
        body = data.get("body") or "(no body)"
        lines = body.splitlines()
        for line in lines[:30]:
            echo(_safe_email_text(line), literal=True)
        if len(lines) > 30 or data.get("truncated"):
            echo("... message preview truncated")
        echo("---")
        echo("")

        if msg.get("claimed"):
            echo("Message Metadata:", level="info")
            echo("  Claimed: Yes")
            claimed_at = msg.get("claimed_at")
            if claimed_at:
                echo(f"  Claimed at: {format_datestamp(claimed_at)}")
            echo("")
        self._message_actions(msg)

    def _display_domain_events(self) -> None:
        """Render typed domain events at the TUI boundary."""
        for event in self.domain.read(self._event_subscription):
            if event.kind in {"info", "ok", "warning", "error"}:
                text = event.payload.get("text", "")
                if text:
                    echo(_safe_email_text(text), literal=True)
            elif event.kind == "claim_changed":
                echo("Message claim state updated.", literal=True)

    def _message_actions(self, msg: Dict[str, Any]) -> None:
        """Handle actions available in the initial read-and-claim release."""
        echo("Actions:", level="info")
        echo("  c   = claim/unclaim")
        echo("  any key = back to list")
        echo("")

        try:
            key = getch()
            if key and key.upper() == "C":
                self._claim_message(msg)
            # Any other key goes back to list
        except (EOFError, KeyboardInterrupt):
            pass

    def _claim_message(self, msg: Dict[str, Any]) -> None:
        """Submit a typed claim/unclaim request to the Postoffice domain."""
        assert self.current_user is not None
        request_type = (
            UnclaimMessageRequest if msg.get("claimed") else ClaimMessageRequest
        )
        result = self.domain.request(
            request_type(
                moniker=self.current_user,
                mailbox_name=self.current_mailbox,
                uid=int(msg["uid"]),
            )
        )
        self._display_domain_events()
        if not result.ok:
            echo(
                _safe_email_text(result.message or result.code),
                level="error",
                literal=True,
            )
            return
        claim = result.data.get("claim", {})
        msg["claimed"] = bool(claim.get("claimed"))
        msg["claimed_by"] = claim.get("claimed_by")
        msg["claimed_at"] = claim.get("claimed_at")


def run(args: Any, current_user: Optional[str] = None, pool: Any = None) -> int:
    """Module-level entry point for the message TUI.

    Wraps :class:`MessageInterface` so callers (e.g.
    ``postoffice.__main__``) can invoke ``from .tui.message_interface
    import run`` and call ``run(args, current_user, pool=pool)``
    uniformly. The legacy signature accepted ``(args, current_user,
    pool)``; the current ``MessageInterface`` takes only ``args`` and
    pulls ``loginid`` / ``issuperuser`` from the namespace.
    """
    if current_user is not None:
        args.loginid = current_user
    return MessageInterface(args).run()


def _safe_email_text(value: Any, *, escape_markup: bool = False) -> str:
    """Remove terminal controls and optionally neutralize BBS markup."""
    text = str(value or "")
    bidi_controls = {"RLO", "LRO", "PDF", "RLE", "LRE", "RLI", "LRI", "FSI", "PDI"}
    cleaned = "".join(
        char
        for char in text
        if char in "\n\r\t"
        or (
            unicodedata.category(char) not in {"Cc", "Cs"}
            and unicodedata.bidirectional(char) not in bidi_controls
        )
    )
    if escape_markup:
        cleaned = cleaned.replace("{", "{{").replace("}", "}}")
    return cleaned
