# tui/message_interface.py
# Text User Interface for reading and managing postoffice messages

import unicodedata
from typing import Any, List, Dict, Optional
from bbsengine6.io import echo, inputboolean, inputstring
from bbsengine6.menu_next import MenuOption
from ..dates import format_datestamp
from ..domain import PostofficeDomain
from .menu import read_line_menu, read_listbox_items
from ..requests import (
    ClaimMessageRequest,
    DeleteMessageRequest,
    ListMailboxesRequest,
    ListMessagesRequest,
    ReplyMessageRequest,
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
            echo("Commands: list/messages, quit")
            command = read_line_menu(
                self.args,
                "postoffice> ",
                (
                    MenuOption("l", "List messages", aliases=("list", "messages")),
                    MenuOption("x", "Exit", aliases=("q", "quit", "exit")),
                ),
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
            if not self.messages:
                echo("No messages remain in this mailbox", level="info")
                return
            echo("")
            echo(f"=== Messages: {self.current_mailbox} ===", level="info")
            echo("Choose a message; n/p change pages; x goes back.")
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
        """Read a paged selection through the shared menu_next adapter."""
        return read_listbox_items(self.args, title, prompt, entries)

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
        """Offer reply, delete, claim, and back actions for the current UID."""
        echo("Actions:", level="info")
        echo("  reply (r), delete (d), claim/unclaim (c), back (b)")
        echo("")
        choice = read_line_menu(
            self.args,
            "Message action: ",
            (
                MenuOption("r", "Reply", aliases=("reply",)),
                MenuOption("d", "Delete", aliases=("delete",)),
                MenuOption("c", "Claim/unclaim", aliases=("claim", "unclaim")),
                MenuOption("b", "Back", aliases=("back", "q", "x")),
            ),
            default="b",
            help="Reply (r), delete (d), claim/unclaim (c), or back (b)",
        )
        if choice.key == "r":
            self._reply_message(msg)
        elif choice.key == "d":
            self._delete_message(msg)
        elif choice.key == "c":
            self._claim_message(msg)

    def _compose_reply(self) -> Optional[str]:
        """Read a bounded multiline reply; '.' sends and '/cancel' aborts."""
        echo("Enter reply text one line at a time; a single '.' sends, /cancel aborts.")
        lines: list[str] = []
        total_bytes = 0
        while True:
            try:
                line = inputstring("reply> ", args=self.args, max_len=998)
            except (EOFError, KeyboardInterrupt):
                echo("Reply cancelled", level="info")
                return None
            if line == "/cancel":
                echo("Reply cancelled", level="info")
                return None
            if line == ".":
                body = "\n".join(lines)
                if not body.strip():
                    echo("Reply body is empty", level="warn")
                    return None
                return body
            if line == "..":
                line = "."
            next_size = total_bytes + len(line.encode("utf-8")) + 1
            if next_size > 64 * 1024:
                echo("Reply body is limited to 64 KiB", level="error")
                return None
            lines.append(line)
            total_bytes = next_size

    def _reply_message(self, msg: Dict[str, Any]) -> None:
        body = self._compose_reply()
        if body is None:
            return
        result = self.domain.request(
            ReplyMessageRequest(
                moniker=self.current_user,
                mailbox_name=self.current_mailbox,
                uid=int(msg["uid"]),
                body=body,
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
        echo(_safe_email_text(result.message), level="info", literal=True)

    def _delete_message(self, msg: Dict[str, Any]) -> None:
        uid = int(msg["uid"])
        if not inputboolean(f"Delete message UID {uid}? [Y/N]: ", default="N"):
            echo("Delete cancelled", level="info")
            return
        result = self.domain.request(
            DeleteMessageRequest(
                moniker=self.current_user,
                mailbox_name=self.current_mailbox,
                uid=uid,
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
        self.messages = [item for item in self.messages if int(item["uid"]) != uid]
        echo(_safe_email_text(result.message), level="info", literal=True)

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
