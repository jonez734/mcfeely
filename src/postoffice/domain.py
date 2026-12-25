"""Postoffice application domain at the bbsengine6 front-end seam.

This module owns IMAP operations and returns typed seam results. It does not
read terminal input or print; the TUI and API adapt the same requests/results.
"""

from __future__ import annotations

import smtplib
from contextlib import contextmanager
from email.message import Message
from email.parser import BytesParser
from email.policy import default
from typing import Any, Callable, Iterator, Optional
import re

from bbsengine6 import database, io
from bbsengine6.seam.codes import ErrorCode
from bbsengine6.seam.domain import Domain
from bbsengine6.seam.events import Event
from bbsengine6.seam.requests import LoginRequest, Request
from bbsengine6.seam.results import ActionResult, refusal, success

from . import imap_lib
from .requests import (
    ClaimMessageRequest,
    CheckMailRequest,
    DeleteMessageRequest,
    ListMailboxesRequest,
    ListMessagesRequest,
    ReplyMessageRequest,
    ReadMessageRequest,
    UnclaimMessageRequest,
)
from . import smtp_client
from .services import postoffice_client

class PostofficeDomain:
    """One member-facing Postoffice domain shared by TUI/API front ends."""

    def __init__(
        self,
        args: Any,
        *,
        connect_member: Optional[Callable[[Any, str], Any]] = None,
        db_connect: Optional[Callable[[Any], Any]] = None,
    ) -> None:
        self.args = args
        self._connect_member_override = connect_member
        self._db_connect = db_connect or database.connect
        self._seam = Domain("postoffice")
        self._seam.register_kind("claim_changed")
        self._seam.on(LoginRequest, self._login)
        self._seam.on(ListMailboxesRequest, self._list_mailboxes)
        self._seam.on(CheckMailRequest, self._check_mail)
        self._seam.on(ListMessagesRequest, self._list_messages)
        self._seam.on(ReadMessageRequest, self._read_message)
        self._seam.on(DeleteMessageRequest, self._delete_message)
        self._seam.on(ReplyMessageRequest, self._reply_message)
        self._seam.on(ClaimMessageRequest, self._claim_message)
        self._seam.on(UnclaimMessageRequest, self._unclaim_message)

    def subscribe(self, *, debug: bool = False) -> int:
        return self._seam.subscribe(debug=debug)

    def read(self, subscription_id: int) -> list[Event]:
        return self._seam.read(subscription_id)

    def set_debug(self, subscription_id: int, enabled: bool) -> None:
        self._seam.set_debug(subscription_id, enabled)

    def expire_idle(self, idle_seconds: Optional[float] = None) -> list[int]:
        return self._seam.expire_idle(idle_seconds)

    def request(self, request: Request) -> ActionResult:
        result = self._seam.request(request)
        scope = getattr(request, "mailbox_name", None) or request.scope
        if result.message:
            kind = "ok" if result.ok else "error"
            self._seam.emit(
                Event(
                    kind,
                    scope,
                    request.moniker,
                    {"code": result.code, "text": result.message},
                )
            )
        return result

    @contextmanager
    def _member_connection(self, moniker: str) -> Iterator[Any]:
        if not moniker or not moniker.strip():
            raise PermissionError("A logged-in member is required")
        if self._connect_member_override is not None:
            conn = self._connect_member_override(self.args, moniker)
        else:
            credentials = imap_lib.get_imap_credentials(
                self.args, member_moniker=moniker
            )
            conn = imap_lib.connect_cyrus(credentials, timeout=10) if credentials else None
        if conn is None:
            raise ConnectionError("Could not authenticate to the configured Cyrus server")
        try:
            yield conn
        finally:
            try:
                conn.logout()
            except Exception:
                try:
                    conn.shutdown()
                except Exception:
                    pass

    @contextmanager
    def _database_connection(self) -> Iterator[Any]:
        resource = self._db_connect(self.args)
        if hasattr(resource, "__enter__"):
            with resource as conn:
                yield conn
        else:
            try:
                yield resource
            finally:
                close = getattr(resource, "close", None)
                if callable(close):
                    close()

    def _login(self, request: LoginRequest) -> ActionResult:
        moniker = (request.moniker or "").strip()
        if not moniker or not request.password:
            return refusal(
                ErrorCode.INVALID_CREDENTIALS.value,
                "A member name and password are required",
            )
        try:
            from bbsengine6.member.lib import checkpassword

            valid = checkpassword(self.args, request.password, membermoniker=moniker)
        except Exception:
            io.echo("Postoffice seam login could not reach the member store", level="error")
            return refusal(ErrorCode.AUTH_UNAVAILABLE.value, "Authentication is unavailable")
        if not valid:
            return refusal(ErrorCode.INVALID_CREDENTIALS.value, "Invalid member name or password")
        return success({"moniker": moniker}, message="Logged in")

    def _list_mailboxes(self, request: ListMailboxesRequest) -> ActionResult:
        try:
            with self._member_connection(request.moniker or "") as conn:
                mailboxes = imap_lib.list_mailboxes(conn)
            return success(
                {"mailboxes": mailboxes},
                message=f"Found {len(mailboxes)} mailbox(es)",
            )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo("Postoffice could not list Cyrus mailboxes", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not list Cyrus mailboxes")

    def _check_mail(self, request: CheckMailRequest) -> ActionResult:
        """Count unseen mail only in folders visible to the authenticated member."""
        try:
            with self._member_connection(request.moniker or "") as conn:
                mailboxes = imap_lib.list_mailboxes(conn)
                unread = 0
                errors: list[str] = []
                checked = 0
                for entry in mailboxes:
                    name = entry["name"]
                    status, data = conn.status(name, "(UNSEEN)")
                    if status != "OK":
                        errors.append(f"{name}: {data!r}")
                        continue
                    response = b" ".join(
                        item if isinstance(item, bytes) else b""
                        for item in (data or [])
                    )
                    match = re.search(rb"UNSEEN\s+(\d+)", response, re.IGNORECASE)
                    if not match:
                        errors.append(f"{name}: STATUS response omitted UNSEEN")
                        continue
                    unread += int(match.group(1))
                    checked += 1
            data = {
                "mailboxes_checked": checked,
                "total_unread": unread,
                "errors": errors,
            }
            if errors:
                return refusal(
                    ErrorCode.SERVICE_ERROR.value,
                    "Some visible mailboxes could not be checked",
                    data,
                )
            return success(data, message=f"Checked {checked} visible mailbox(es)")
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo("Postoffice check-mail request failed", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not check Cyrus mail")

    def _list_messages(self, request: ListMessagesRequest) -> ActionResult:
        mailbox = request.mailbox_name.strip()
        if not mailbox:
            return refusal(ErrorCode.INVALID_ACTION.value, "A mailbox name is required")
        limit = max(1, min(int(request.limit), 200))
        try:
            with self._member_connection(request.moniker or "") as conn:
                if not imap_lib.select_mailbox(conn, mailbox, readonly=True):
                    return refusal(
                        ErrorCode.NOT_IN_SCOPE.value,
                        f"Cyrus denied access to mailbox {mailbox}",
                    )
                uidvalidity = imap_lib.get_uidvalidity(conn)
                uids = sorted(
                    imap_lib.search_uids(conn, "UNDELETED"), reverse=True
                )[:limit]
                messages = []
                for uid in uids:
                    headers = imap_lib.get_message_headers(conn, uid)
                    claim = imap_lib.get_claim_state(conn, uid)
                    messages.append(
                        {
                            "uid": uid,
                            "message_id": str(headers.get("message_id") or ""),
                            "from": str(headers.get("from_addr") or "Unknown"),
                            "subject": str(headers.get("subject") or "(no subject)"),
                            "date": str(headers.get("date") or ""),
                            "claimed": claim.is_claimed,
                            "claimed_by": claim.claimed_by,
                            "claimed_at": claim.claimed_at,
                        }
                    )
            return success(
                {"mailbox": mailbox, "uidvalidity": uidvalidity, "messages": messages},
                message=f"Loaded {len(messages)} message(s)",
            )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo(f"Postoffice could not read mailbox {mailbox}", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not read the mailbox")

    def _read_message(self, request: ReadMessageRequest) -> ActionResult:
        mailbox = request.mailbox_name.strip()
        if not mailbox or request.uid <= 0:
            return refusal(ErrorCode.INVALID_ACTION.value, "A mailbox and valid UID are required")
        try:
            with self._member_connection(request.moniker or "") as conn:
                if not imap_lib.select_mailbox(conn, mailbox, readonly=True):
                    return refusal(
                        ErrorCode.NOT_IN_SCOPE.value,
                        f"Cyrus denied access to mailbox {mailbox}",
                    )
                headers = imap_lib.get_message_headers(conn, request.uid)
                source = imap_lib.get_message_source(
                    conn, request.uid, max_bytes=request.max_bytes
                )
                if source is None:
                    return refusal(ErrorCode.SCOPE_NOT_FOUND.value, "Message UID not found")
                message = BytesParser(policy=default).parsebytes(source)
                return success(
                    {
                        "mailbox": mailbox,
                        "uid": request.uid,
                        "from": str(headers.get("from_addr") or "Unknown"),
                        "subject": str(headers.get("subject") or "(no subject)"),
                        "date": str(headers.get("date") or ""),
                        "body": _plain_text(message),
                        "truncated": len(source) >= request.max_bytes,
                    },
                    message="Message loaded",
                )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo(
                f"Postoffice could not fetch UID {request.uid} from {mailbox}",
                level="error",
            )
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not fetch the message")

    def _delete_message(self, request: DeleteMessageRequest) -> ActionResult:
        mailbox = request.mailbox_name.strip()
        uid = request.uid
        if not mailbox or isinstance(uid, bool) or uid <= 0:
            return refusal(ErrorCode.INVALID_ACTION.value, "A mailbox and valid UID are required")
        try:
            with self._member_connection(request.moniker or "") as conn:
                if not imap_lib.select_mailbox(conn, mailbox, readonly=False):
                    return refusal(
                        ErrorCode.NOT_IN_SCOPE.value,
                        f"Cyrus denied delete access to mailbox {mailbox}",
                    )
                marked, expunged = imap_lib.delete_message_by_uid(conn, uid)
            message = (
                "Message deleted"
                if expunged
                else "Message marked deleted; server will expunge it later"
            )
            return success(
                {"mailbox": mailbox, "uid": uid, "deleted": marked, "expunged": expunged},
                message=message,
            )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo(f"Postoffice could not delete UID {uid} from {mailbox}", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not delete the message")

    def _member_email(self, moniker: str) -> Optional[str]:
        """Return a member's configured email address without logging PII."""
        with self._database_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT email FROM engine.__member WHERE moniker = %s",
                    (moniker,),
                )
                row = cur.fetchone()
        if isinstance(row, dict):
            value = row.get("email")
        elif isinstance(row, (tuple, list)) and row:
            value = row[0]
        else:
            value = None
        return str(value).strip() if value else None

    def _reply_message(self, request: ReplyMessageRequest) -> ActionResult:
        mailbox = request.mailbox_name.strip()
        uid = request.uid
        body = request.body
        moniker = request.moniker or ""
        if not mailbox or isinstance(uid, bool) or uid <= 0 or not moniker:
            return refusal(
                ErrorCode.INVALID_ACTION.value,
                "A member, mailbox, and valid UID are required",
            )
        if not isinstance(body, str) or not body.strip():
            return refusal(ErrorCode.INVALID_ACTION.value, "Reply text must not be empty")
        if len(body.encode("utf-8")) > 64 * 1024:
            return refusal(ErrorCode.INVALID_ACTION.value, "Reply text exceeds 64 KiB")
        try:
            with self._member_connection(moniker) as conn:
                if not imap_lib.select_mailbox(conn, mailbox, readonly=True):
                    return refusal(
                        ErrorCode.NOT_IN_SCOPE.value,
                        f"Cyrus denied access to mailbox {mailbox}",
                    )
                headers = imap_lib.get_message_headers(conn, uid)
            if not headers:
                return refusal(ErrorCode.SCOPE_NOT_FOUND.value, "Message UID not found")

            settings = smtp_client.smtp_settings_from_args(self.args)
            sender_address = settings.from_address or self._member_email(moniker)
            if not sender_address:
                return refusal(
                    ErrorCode.INVALID_ACTION.value,
                    "Set the member email address or configure smtp.from_address before replying",
                )

            receipt = smtp_client.send_reply(
                self.args,
                moniker=moniker,
                sender_address=sender_address,
                headers=headers,
                body=body,
            )
            return success(
                {"mailbox": mailbox, "uid": uid, "reply": receipt},
                message=f"Reply sent to {receipt['to']}",
            )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except smtp_client.SMTPConfigurationError as exc:
            return refusal(ErrorCode.SERVICE_ERROR.value, str(exc))
        except (ValueError, smtplib.SMTPException, OSError) as exc:
            io.echo(f"Postoffice reply failed for {mailbox} UID {uid}: {exc}", level="warning")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not send the reply")
        except Exception:
            io.echo(f"Postoffice reply failed for {mailbox} UID {uid}", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not send the reply")

    def _claim_message(self, request: ClaimMessageRequest) -> ActionResult:
        return self._change_claim(request, unclaim=False)

    def _unclaim_message(self, request: UnclaimMessageRequest) -> ActionResult:
        return self._change_claim(request, unclaim=True)

    def _change_claim(self, request: Request, *, unclaim: bool) -> ActionResult:
        mailbox = getattr(request, "mailbox_name", "").strip()
        uid = getattr(request, "uid", 0)
        moniker = request.moniker or ""
        if not mailbox or uid <= 0 or not moniker:
            return refusal(ErrorCode.INVALID_ACTION.value, "A member, mailbox, and valid UID are required")
        try:
            with self._member_connection(moniker) as imap_conn:
                with self._database_connection() as db_conn:
                    handler = (
                        postoffice_client.unclaim_message
                        if unclaim
                        else postoffice_client.claim_message
                    )
                    ok = handler(
                        self.args,
                        mailbox,
                        uid,
                        moniker,
                        imap_conn=imap_conn,
                        conn=db_conn,
                    )
                    if not ok:
                        return refusal(
                            ErrorCode.FORBIDDEN.value,
                            "The claim operation was denied or could not be saved",
                        )
                    state = imap_lib.get_claim_state(imap_conn, uid)
            event = Event(
                "claim_changed",
                mailbox,
                moniker,
                {
                    "uid": uid,
                    "claimed": state.is_claimed,
                    "claimed_by": state.claimed_by,
                    "claimed_at": state.claimed_at,
                },
            )
            self._seam.emit(event)
            return success(
                {"mailbox": mailbox, "uid": uid, "claim": event.payload},
                message="Message unclaimed" if unclaim else "Message claimed",
            )
        except PermissionError as exc:
            return refusal(ErrorCode.NOT_AUTHENTICATED.value, str(exc))
        except Exception:
            io.echo(f"Postoffice claim operation failed for {mailbox} UID {uid}", level="error")
            return refusal(ErrorCode.SERVICE_ERROR.value, "Could not update the message claim")


def _plain_text(message: Message, limit: int = 32768) -> str:
    """Extract a bounded plain-text body for the front end."""
    parts = message.walk() if message.is_multipart() else (message,)
    for part in parts:
        if part.get_content_type() != "text/plain":
            continue
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            charset = part.get_content_charset() or "utf-8"
            try:
                return payload[:limit].decode(charset, errors="replace")
            except LookupError:
                return payload[:limit].decode("utf-8", errors="replace")
        text = part.get_payload()
        if isinstance(text, str):
            return text[:limit]
    return "(no text body)"
