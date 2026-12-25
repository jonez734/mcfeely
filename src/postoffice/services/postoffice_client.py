# postoffice/services/postoffice_client.py
# Service-shaped IMAP operations: connect, count UNSEEN, fetch envelopes,
# extract previews, message claim/unclaim, and event firing. Thin wrappers
# over the stdlib imaplib so the rest of the services package doesn't deal
# with imaplib specifics directly.

import imaplib
import hashlib
import re
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
from typing import Any, Dict, List, Optional, Tuple

from bbsengine6 import io

from .. import imap_lib
from .. import message_client
from .config import MailboxConfig

def _claim_owner_token(moniker: str, secret: Optional[str]) -> str:
    flag = message_client.format_claim_flag(moniker, secret)
    if flag.startswith(imap_lib.CLAIM_BY_FLAG_PREFIX):
        return flag[len(imap_lib.CLAIM_BY_FLAG_PREFIX) :]
    if flag.startswith("ClaimedBy"):
        token = flag[len("ClaimedBy") :]
    else:
        token = flag
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,60}", token):
        return hashlib.sha256(moniker.encode("utf-8")).hexdigest()[:16]
    return token


@contextmanager
def _claim_lock(conn: Any, mailbox_name: str, uid: int, uidvalidity: Optional[int]):
    """Use a session advisory lock to serialize concurrent Postoffice claims."""
    if conn is None:
        yield
        return
    key = f"postoffice-claim:{mailbox_name}:{uidvalidity or 0}:{uid}"
    cursor = conn.cursor()
    acquired = False
    try:
        cursor.execute("SELECT pg_try_advisory_lock(hashtext(%s)::bigint)", (key,))
        row = cursor.fetchone()
        if isinstance(row, dict):
            acquired = bool(next(iter(row.values()), False))
        elif isinstance(row, (tuple, list)):
            acquired = bool(row[0]) if row else False
        else:
            acquired = bool(row)
        if not acquired:
            raise imap_lib.IMAPClaimError("Another Postoffice claim is in progress")
        yield
    finally:
        if acquired:
            try:
                cursor.execute("SELECT pg_advisory_unlock(hashtext(%s)::bigint)", (key,))
                cursor.fetchone()
            except Exception as exc:
                io.echo(f"Could not release IMAP claim advisory lock: {exc}", level="error")
        try:
            cursor.close()
        except Exception:
            pass

def connect(
    mailbox: MailboxConfig,
    timeout: Optional[int] = None,
    *,
    readonly: bool = True,
) -> imaplib.IMAP4:
    """Open a verified IMAP session and select the configured mailbox."""
    creds = {
        "host": mailbox.host,
        "port": mailbox.port,
        "username": mailbox.username,
        "password": mailbox.password,
        "use_ssl": mailbox.use_ssl,
        "starttls": mailbox.starttls,
        "accept_self_signed": mailbox.accept_self_signed,
        "cafile": mailbox.cafile,
        "capath": mailbox.capath,
    }
    conn = imap_lib.connect_cyrus(creds, timeout=timeout or 10)
    if conn is None:
        raise ConnectionError(f"Could not authenticate to IMAP server {mailbox.host}")
    try:
        if not imap_lib.select_mailbox(conn, mailbox.mailbox, readonly=readonly):
            raise ConnectionError(
                f"Could not select mailbox {mailbox.mailbox!r}"
            )
        return conn
    except Exception:
        try:
            conn.logout()
        except Exception:
            pass
        raise


def count_unseen(mailbox: MailboxConfig) -> int:
    """Return UNSEEN count; raise connection/protocol failures to the caller."""
    conn = None
    try:
        conn = connect(mailbox, readonly=True)
        typ, data = conn.uid("SEARCH", "CHARSET", "US-ASCII", "UNSEEN")
        if typ != "OK":
            raise ConnectionError(f"IMAP UID SEARCH UNSEEN failed: {data!r}")
        if not data or not data[0]:
            return 0
        return len(data[0].split())
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            try:
                conn.logout()
            except Exception:
                pass


def fetch_envelopes(
    conn: imaplib.IMAP4, limit: int = 5, max_bytes: int = 65536
) -> Tuple[List[bytes], List[Any]]:
    """Fetch bounded raw-message previews for up to ``limit`` unseen UIDs.

    Returns a ``(envelopes, message_ids)`` tuple. ``message_ids`` lists
    the IMAP identifiers that correspond to each envelope (in the same
    order, by position) so the caller can mark them ``\\Seen`` after a
    successful message send. ``message_ids[i]`` corresponds to
    ``envelopes[i]``; either list is empty if the mailbox had no UNSEEN
    messages (or the SEARCH returned an empty set).

    The IMAP ``message_id`` is typed as ``Any`` because imaplib emits
    bytes on a SEARCH split, but downstream ``conn.store`` also accepts
    string IDs; coercing happens at the call site.
    """
    if limit <= 0 or max_bytes <= 0:
        return [], []
    typ, data = conn.uid("SEARCH", "CHARSET", "US-ASCII", "UNSEEN")
    if typ != "OK" or not data or not data[0]:
        return [], []
    message_ids = data[0].split()[:limit]
    envelopes: List[bytes] = []
    fetched_ids: List[Any] = []
    for msg_id in message_ids:
        try:
            uid = int(msg_id.decode("ascii") if isinstance(msg_id, bytes) else msg_id)
            raw_message = imap_lib.get_message_source(conn, uid, max_bytes=max_bytes)
            if raw_message is None:
                continue
            envelopes.append(raw_message)
            fetched_ids.append(uid)
        except Exception:
            continue
    return envelopes, fetched_ids


def extract_preview(envelope_bytes: bytes, body_limit: int = 500) -> Dict[str, str]:
    """Parse an envelope and return {"sender", "subject", "preview"}.

    `body_limit` truncates the text body preview to that many characters.
    """
    parser = BytesParser(policy=default)
    try:
        msg = parser.parsebytes(envelope_bytes)
    except Exception:
        return {"sender": "Unknown", "subject": "No Subject", "preview": ""}

    sender = str(msg.get("From", "Unknown") or "Unknown")
    subject = str(msg.get("Subject", "No Subject") or "No Subject")

    body = ""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        payload = part.get_content()
                    except (LookupError, UnicodeError, AttributeError):
                        payload = None
                    if isinstance(payload, str) and payload:
                        body = payload
                        break
        else:
            try:
                payload = msg.get_content()
            except (LookupError, UnicodeError, AttributeError):
                payload = None
            if isinstance(payload, str):
                body = payload
    except Exception:
        body = ""

    preview = body[:body_limit] if body else ""
    return {"sender": sender, "subject": subject, "preview": preview}


# ---------------------------------------------------------------------------
# Message claim / unclaim + event firing
# ---------------------------------------------------------------------------
# These functions used to live in the top-level postoffice.imap_client module.
# They were merged here when that module was retired in favor of a single
# services.postoffice_client entry point.


def claim_message(
    args,
    mailbox_name: str,
    message_uid: int,
    actor_moniker: str,
    message_id: str = "",
    message_from: str = "",
    message_subject: str = "",
    **kwargs,
) -> bool:
    """
    Claim a message in a shared mailbox.

    Updates Cyrus claim metadata by UID, then fires the BBS event.

    Args:
        args: bbsengine6 args object
        mailbox_name: Mailbox name (e.g., 'shared/support@example.com')
        message_uid: IMAP UID of message
        actor_moniker: Moniker of user claiming message
        message_id: RFC 822 Message-ID (optional, for event data)
        message_from: Message From header (optional, for event data)
        message_subject: Message Subject header (optional, for event data)
        **kwargs: Optional - imap_conn (IMAP connection), conn (DB connection), pool (connection pool)

    Returns: True on success, False on error
    """
    imap_conn = kwargs.get("imap_conn")
    db_conn = kwargs.get("conn")
    try:
        secret = message_client.get_obfuscate_secret(args)
        owner_token = _claim_owner_token(actor_moniker, secret)

        if getattr(args, "debug", False):
            io.echo(
                f"claim request: mailbox={mailbox_name} uid={message_uid}",
                level="debug",
            )

        if imap_conn:
            if db_conn is None:
                raise imap_lib.IMAPClaimError(
                    "A database connection is required to serialize shared claims"
                )
            if not imap_lib.select_mailbox(
                imap_conn, mailbox_name, readonly=False
            ):
                io.echo(f"Could not select {mailbox_name}", level="error")
                return False
            validity = imap_lib.get_uidvalidity(imap_conn)
            with _claim_lock(db_conn, mailbox_name, message_uid, validity):
                state = imap_lib.set_claim_state(
                    imap_conn, message_uid, owner_token
                )
        else:
            state = None

        # Build event data
        event_data: Dict[str, Any] = {
            "event_type": "message-claimed",
            "mailbox_name": mailbox_name,
            "message_uid": message_uid,
            "actor_moniker": actor_moniker,
        }

        if message_id:
            event_data["message_id"] = message_id
        if message_from:
            event_data["from"] = message_from
        if message_subject:
            event_data["subject"] = message_subject
        if state and state.claimed_at:
            event_data["claimed_at"] = state.claimed_at

        event_sent = message_client.fire_event(
            args,
            mailbox_name,
            "message-claimed",
            event_data,
            actor_moniker=actor_moniker,
            conn=db_conn,
            pool=kwargs.get("pool"),
        )
        if not event_sent:
            io.echo("Cyrus claim saved but BBS message send failed", level="warning")
        return True if imap_conn else event_sent

    except Exception as e:
        io.echo(f"postoffice_client.claim_message failed: {e}", level="error")
        return False


def unclaim_message(
    args,
    mailbox_name: str,
    message_uid: int,
    actor_moniker: str,
    **kwargs,
) -> bool:
    """
    Unclaim a message in a shared mailbox (remove claim flag).

    Updates Cyrus and sends a BBS message event.

    Args:
        args: bbsengine6 args object
        mailbox_name: Mailbox name
        message_uid: IMAP UID of message
        actor_moniker: Moniker of user unclaiming message
        **kwargs: Optional - imap_conn (IMAP connection), conn (DB connection), pool (connection pool)

    Returns: True on success, False on error
    """
    imap_conn = kwargs.get("imap_conn")
    db_conn = kwargs.get("conn")
    try:
        secret = message_client.get_obfuscate_secret(args)
        owner_token = _claim_owner_token(actor_moniker, secret)

        if getattr(args, "debug", False):
            io.echo(
                f"unclaim request: mailbox={mailbox_name} uid={message_uid}",
                level="debug",
            )

        # If IMAP connection provided, remove the flag
        if imap_conn:
            if db_conn is None:
                raise imap_lib.IMAPClaimError(
                    "A database connection is required to serialize shared claims"
                )
            if not imap_lib.select_mailbox(
                imap_conn, mailbox_name, readonly=False
            ):
                io.echo(f"Could not select {mailbox_name}", level="error")
                return False
            validity = imap_lib.get_uidvalidity(imap_conn)
            with _claim_lock(db_conn, mailbox_name, message_uid, validity):
                imap_lib.clear_claim_state(imap_conn, message_uid, owner_token)

        # Build event data
        event_data: Dict[str, Any] = {
            "event_type": "message-unclaimed",
            "mailbox_name": mailbox_name,
            "message_uid": message_uid,
            "actor_moniker": actor_moniker,
        }

        # Send a BBS message event.
        event_sent = message_client.fire_event(
            args,
            mailbox_name,
            "message-unclaimed",
            event_data,
            actor_moniker=actor_moniker,
            conn=db_conn,
            pool=kwargs.get("pool"),
        )
        if not event_sent:
            io.echo("Cyrus unclaim saved but BBS message send failed", level="warning")
        return True if imap_conn else event_sent

    except Exception as e:
        io.echo(f"postoffice_client.unclaim_message failed: {e}", level="error")
        return False


def fire_new_message_event(
    args,
    mailbox_name: str,
    message_uid: int,
    message_id: str,
    message_from: str,
    message_subject: str,
    **kwargs,
) -> bool:
    """
    Send a BBS message for a newly arrived mail message.

    Args:
        args: bbsengine6 args object
        mailbox_name: Mailbox name
        message_uid: IMAP UID
        message_id: RFC 822 Message-ID
        message_from: From header
        message_subject: Subject header
        **kwargs: Optional - conn (DB connection), pool (connection pool)

    Returns: True on success, False on error
    """
    try:
        event_data: Dict[str, Any] = {
            "event_type": "message-new",
            "mailbox_name": mailbox_name,
            "message_uid": message_uid,
            "message_id": message_id,
            "from": message_from,
            "subject": message_subject,
        }

        return message_client.fire_event(
            args,
            mailbox_name,
            "message-new",
            event_data,
            actor_moniker=None,
            conn=kwargs.get("conn"),
            pool=kwargs.get("pool"),
        )

    except Exception as e:
        io.echo(f"postoffice_client.fire_new_message_event failed: {e}", level="error")
        return False


def fire_flag_changed_event(
    args,
    mailbox_name: str,
    message_uid: int,
    flag_name: str,
    added: bool,
    actor_moniker: Optional[str] = None,
    **kwargs,
) -> bool:
    """
    Send a BBS message for a flag change on a mail message.

    Args:
        args: bbsengine6 args object
        mailbox_name: Mailbox name
        message_uid: IMAP UID
        flag_name: Flag name (e.g., '\\Seen')
        added: True if flag was added, False if removed
        actor_moniker: User who triggered flag change (optional)
        **kwargs: Optional - conn (DB connection), pool (connection pool)

    Returns: True on success, False on error
    """
    try:
        event_data: Dict[str, Any] = {
            "event_type": "message-flagged",
            "mailbox_name": mailbox_name,
            "message_uid": message_uid,
            "flag_name": flag_name,
            "added": added,
        }

        return message_client.fire_event(
            args,
            mailbox_name,
            "message-flagged",
            event_data,
            actor_moniker=actor_moniker,
            conn=kwargs.get("conn"),
            pool=kwargs.get("pool"),
        )

    except Exception as e:
        io.echo(f"postoffice_client.fire_flag_changed_event failed: {e}", level="error")
        return False


def fire_message_deleted_event(
    args, mailbox_name: str, message_uid: int, **kwargs
) -> bool:
    """
    Send a BBS message for message deletion/expunge.

    Args:
        args: bbsengine6 args object
        mailbox_name: Mailbox name
        message_uid: IMAP UID
        **kwargs: Optional - conn (DB connection), pool (connection pool)

    Returns: True on success, False on error
    """
    try:
        event_data: Dict[str, Any] = {
            "event_type": "message-deleted",
            "mailbox_name": mailbox_name,
            "message_uid": message_uid,
        }

        return message_client.fire_event(
            args,
            mailbox_name,
            "message-deleted",
            event_data,
            actor_moniker=None,
            conn=kwargs.get("conn"),
            pool=kwargs.get("pool"),
        )

    except Exception as e:
        io.echo(f"postoffice_client.fire_message_deleted_event failed: {e}", level="error")
        return False
