# imap_lib.py
# Cyrus IMAP utilities for Postoffice mailbox access and monitoring.
# Provides functional helpers for IMAP operations specific to Cyrus.

import base64
import email.policy
import imaplib
import re
import ssl
from datetime import datetime, timezone
from email.parser import BytesParser
from typing import Optional, Dict, Set, Tuple, Any, Iterable

from bbsengine6 import io

_IMAP_ERROR = imaplib.IMAP4.error
_insecure_warned = False


def _warn_insecure_once(host: str) -> None:
    """Emit the DEV-only warning the first time we build an unverified context."""
    global _insecure_warned
    if _insecure_warned:
        return
    _insecure_warned = True
    io.echo(
        f"WARNING: TLS certificate verification is disabled for IMAP "
        f"connections to {host} (accept_self_signed=true). This is "
        f"vulnerable to MITM attacks and should be turned off in production.",
        level="warning",
    )


def _value(source: Any, name: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(name, default)
    try:
        attributes = vars(source)
    except TypeError:
        attributes = {}
    if name in attributes:
        return attributes[name]
    # unittest.mock creates attributes lazily. Reading its children without
    # invoking __getattr__ keeps absent optional settings at their defaults.
    children = attributes.get("_mock_children")
    if isinstance(children, dict) and name in children:
        return children[name]
    return default


def _get_auth_password(*args: Any, **kwargs: Any) -> Optional[str]:
    """Load the password subsystem only when an interactive login needs it."""
    from .password_auth import get_auth_password

    return get_auth_password(*args, **kwargs)


def _resolve_accept_self_signed(args_or_creds, explicit: Optional[bool]) -> bool:
    """Resolve the legacy development-only TLS bypass (secure default: False)."""
    if explicit is not None:
        return explicit
    return bool(_value(args_or_creds, "accept_self_signed", False))


def _build_insecure_ssl_context() -> ssl.SSLContext:
    """Build a client SSLContext that does not verify peer certificates."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _build_ssl_context(args_or_creds: Any, insecure: bool) -> ssl.SSLContext:
    if insecure:
        host = _value(args_or_creds, "host", "configured IMAP server")
        _warn_insecure_once(str(host))
        return _build_insecure_ssl_context()
    return ssl.create_default_context(
        cafile=_value(args_or_creds, "cafile"),
        capath=_value(args_or_creds, "capath"),
    )


def _imap_capabilities(imap: imaplib.IMAP4) -> set[str]:
    return {
        capability.decode("ascii", "replace").upper()
        if isinstance(capability, bytes)
        else str(capability).upper()
        for capability in getattr(imap, "capabilities", ())
    }


def get_imap_credentials(
    args: Any,
    member_moniker: Optional[str] = None,
    mailbox_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Get IMAP credentials with fallback to password management system.

    Priority order:
    1. args.imaphost/imapuser/imappassword (direct config, highest priority)
    2. Password management system (member_moniker required)
    3. None (no credentials available)

    Args:
        args: bbsengine6 args object with IMAP configuration
        member_moniker: Member's moniker for per-member password lookup
        mailbox_id: Mailbox ID for shared mailbox password lookup

    Returns:
        Dict with 'host', 'port', 'username', 'password' keys, or None
    """
    host = _value(args, "imaphost")
    if not host:
        return None
    port = int(_value(args, "imapport", 993) or 993)
    configured_username = _value(args, "imapuser")
    configured_password = _value(args, "imappassword")

    # Interactive client sessions must authenticate as the BBS member so
    # Cyrus ACLs, rather than a shared service login, control mailbox access.
    if member_moniker:
        username = member_moniker
        if configured_username and "{moniker}" in str(configured_username):
            username = str(configured_username).format(moniker=member_moniker)
        elif configured_username == member_moniker:
            username = str(configured_username)

        if configured_password and configured_username == username:
            return {
                "host": host,
                "port": port,
                "username": username,
                "password": configured_password,
                "use_ssl": bool(_value(args, "use_ssl", True)),
                "starttls": bool(_value(args, "starttls", True)),
                "accept_self_signed": bool(_value(args, "accept_self_signed", False)),
                "cafile": _value(args, "cafile"),
                "capath": _value(args, "capath"),
            }
        try:
            system_password = _get_auth_password(
                args,
                # Cyrus shared folders are accessed through the member's own
                # login and mailbox ACLs, never through a shared mailbox login.
                mailbox_id=None,
                member_moniker=member_moniker,
                password_type="inbound",
                requester_moniker=member_moniker,
            )

            if system_password:
                return {
                    "host": host,
                    "port": port,
                    "username": username,
                    "password": system_password,
                    "use_ssl": bool(_value(args, "use_ssl", True)),
                    "starttls": bool(_value(args, "starttls", True)),
                    "accept_self_signed": bool(_value(args, "accept_self_signed", False)),
                    "cafile": _value(args, "cafile"),
                    "capath": _value(args, "capath"),
                }
        except Exception as e:
            if getattr(args, "debug", False):
                io.echo(
                    f"imap_lib.get_imap_credentials: password lookup failed: {e}",
                    level="debug",
                )

        return None

    # Non-interactive compatibility path for an explicitly configured
    # service mailbox. It is not used by the per-member TUI.
    if configured_username and configured_password:
        return {
            "host": host,
            "port": port,
            "username": configured_username,
            "password": configured_password,
            "use_ssl": bool(_value(args, "use_ssl", True)),
            "starttls": bool(_value(args, "starttls", True)),
            "accept_self_signed": bool(_value(args, "accept_self_signed", False)),
            "cafile": _value(args, "cafile"),
            "capath": _value(args, "capath"),
        }
    return None


def connect_cyrus(
    args_or_creds,
    readonly: bool = True,
    timeout: int = 10,
    member_moniker: Optional[str] = None,
    mailbox_id: Optional[int] = None,
    accept_self_signed: Optional[bool] = None,
) -> Optional[imaplib.IMAP4]:
    """
    Connect to Cyrus IMAP server.

    Credentials loaded with fallback:
    1. Direct dict with 'host'/'port'/'username'/'password' keys
    2. Direct args (args.imaphost/imapuser/imappassword) - highest priority
    3. Password management system (requires member_moniker)
    4. Error if no credentials found

    Args:
        args_or_creds: Either args object or pre-fetched creds dict
        readonly: If True, open mailboxes read-only
        timeout: Connection timeout in seconds
        member_moniker: Member moniker for password system lookup (optional)
        mailbox_id: Mailbox ID for shared mailbox lookup (optional)
        accept_self_signed: Legacy development-only TLS bypass. The secure
            default is certificate and hostname verification.

    Returns:
        Connected secure IMAP4 object, or None on error
    """
    imap: Optional[imaplib.IMAP4] = None
    try:
        if isinstance(args_or_creds, dict):
            creds = args_or_creds
            args = None
        else:
            args = args_or_creds
            creds = get_imap_credentials(
                args,
                member_moniker=member_moniker,
                mailbox_id=mailbox_id,
            )

        if not creds:
            io.echo(
                "imap_lib.connect_cyrus: Missing IMAP credentials (host/user/pass)",
                level="error",
            )
            return None

        host = creds["host"]
        port = int(creds.get("port") or (993 if creds.get("use_ssl", True) else 143))
        username = creds["username"]
        password = creds["password"]

        insecure = _resolve_accept_self_signed(creds, accept_self_signed)
        ctx = _build_ssl_context(creds, insecure)
        if creds.get("use_ssl", True):
            conn: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                host, port, ssl_context=ctx, timeout=timeout
            )
        else:
            conn = imaplib.IMAP4(host, port, timeout=timeout)
            if not creds.get("starttls", True):
                raise ValueError("Plaintext IMAP login is disabled; STARTTLS is required")
            if "STARTTLS" not in _imap_capabilities(conn):
                raise ConnectionError("IMAP server does not advertise STARTTLS")
            status, response = conn.starttls(ssl_context=ctx)
            if status != "OK":
                raise ConnectionError(f"IMAP STARTTLS failed: {response!r}")
        imap = conn
        imap.login(username, password)

        debug = (
            getattr(args_or_creds, "debug", False)
            if not isinstance(args_or_creds, dict)
            else False
        )
        if debug:
            io.echo(f"imap_lib.connect_cyrus: Connected to {host}:{port}", level="debug")

        return imap

    except _IMAP_ERROR as e:
        io.echo(f"imap_lib.connect_cyrus: IMAP login failed: {e}", level="error")
        try:
            if "imap" in locals():
                if imap is not None:
                    imap.logout()
        except Exception:
            pass
        return None
    except Exception as e:
        io.echo(f"imap_lib.connect_cyrus: Connection failed: {e}", level="error")
        try:
            if "imap" in locals():
                if imap is not None:
                    imap.logout()
        except Exception:
            pass
        return None


def select_mailbox(
    imap: imaplib.IMAP4,
    mailbox_name: str,
    readonly: bool = True,
) -> bool:
    """
    Select a mailbox on the IMAP server.

    Args:
        imap: Connected IMAP4_SSL object
        mailbox_name: Mailbox name (e.g., 'Shared Folders/support@example.com')
        readonly: If True, open read-only

    Returns:
        True on success, False on error
    """
    try:
        # imaplib._command sends string arguments verbatim; SELECT/EXAMINE
        # mailbox names containing spaces must be supplied as quoted strings.
        quoted_mailbox = (
            '"' + mailbox_name.replace("\\", "\\\\").replace('"', '\\"') + '"'
        )
        status, response = imap.select(quoted_mailbox, readonly=readonly)
        if status != "OK":
            io.echo(
                f"imap_lib.select_mailbox: Failed to select {mailbox_name}: {response!r}",
                level="error",
            )
            return False
        return True
    except Exception as e:
        io.echo(f"imap_lib.select_mailbox[{mailbox_name}]: {e}", level="error")
        return False


def get_all_uids(imap: imaplib.IMAP4) -> Set[int]:
    """
    Get all message UIDs in currently selected mailbox.

    Args:
        imap: Connected IMAP4_SSL object (mailbox must be selected)

    Returns:
        Set of UIDs, empty set on error
    """
    try:
        return search_uids(imap, "ALL")
    except Exception as e:
        io.echo(f"imap_lib.get_all_uids: {e}", level="error")
        return set()


def search_uids(imap: imaplib.IMAP4, criterion: str = "ALL") -> Set[int]:
    """Search the selected mailbox by UID and distinguish errors from empty."""
    status, data = imap.uid("SEARCH", "CHARSET", "US-ASCII", criterion)
    if status != "OK":
        raise ConnectionError(f"IMAP UID SEARCH failed: {data!r}")
    if not data or not data[0]:
        return set()
    uids: set[int] = set()
    for raw_uid in data[0].split():
        try:
            value = raw_uid.decode("ascii") if isinstance(raw_uid, bytes) else raw_uid
            uids.add(int(value))
        except (ValueError, UnicodeError):
            continue
    return uids


def get_uidvalidity(imap: imaplib.IMAP4) -> Optional[int]:
    """Read UIDVALIDITY for the currently selected mailbox, if available."""
    try:
        response = imap.response("UIDVALIDITY")
        values = response[1] if response and len(response) > 1 else None
        if not values:
            return None
        raw = values[0]
        if isinstance(raw, bytes):
            raw = raw.decode("ascii", errors="strict")
        match = re.search(r"\d+", str(raw))
        return int(match.group(0)) if match else None
    except (ValueError, UnicodeError, TypeError):
        return None


def list_mailboxes(
    imap: imaplib.IMAP4, reference: str = "", pattern: str = "*"
) -> list[dict[str, Any]]:
    """List visible mailboxes and parse the LIST response conservatively."""
    status, data = imap.list(reference, pattern)
    if status != "OK" or not data:
        raise ConnectionError(f"IMAP LIST failed: {data!r}")
    result: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, bytes):
            continue
        match = re.match(
            rb'^\(([^)]*)\)\s+(?:"((?:\\.|[^"])*)"|(\S+))\s+'
            rb'(?:"((?:\\.|[^"])*)"|(\S+))$',
            row.strip(),
        )
        if not match:
            continue
        flags = tuple(x.decode("ascii", "replace") for x in match.group(1).split())
        delimiter_raw = match.group(2) or match.group(3) or b""
        name_raw = match.group(4) or match.group(5) or b""
        delimiter = _decode_imap_mailbox_name(_unquote_imap_bytes(delimiter_raw))
        name = _decode_imap_mailbox_name(_unquote_imap_bytes(name_raw))
        if not name or "\\Noselect" in flags:
            continue
        result.append({"name": name, "flags": flags, "delimiter": delimiter})
    return result


def _unquote_imap_bytes(value: bytes) -> bytes:
    """Unescape a quoted IMAP string returned inside a LIST response."""
    output = bytearray()
    index = 0
    while index < len(value):
        char = value[index]
        if char == 0x5C and index + 1 < len(value):
            index += 1
            char = value[index]
        output.append(char)
        index += 1
    return bytes(output)


def _decode_imap_mailbox_name(value: bytes) -> str:
    """Decode Cyrus' modified UTF-7 mailbox names (or UTF-8 names)."""
    if b"&" not in value:
        return value.decode("utf-8", "replace")
    output: list[str] = []
    offset = 0
    while offset < len(value):
        amp = value.find(b"&", offset)
        if amp < 0:
            output.append(value[offset:].decode("utf-8", "replace"))
            break
        output.append(value[offset:amp].decode("utf-8", "replace"))
        end = value.find(b"-", amp + 1)
        if end < 0:
            output.append(value[amp:].decode("utf-8", "replace"))
            break
        encoded = value[amp + 1 : end]
        if not encoded:
            output.append("&")
        else:
            try:
                encoded = encoded.replace(b",", b"/")
                encoded += b"=" * ((-len(encoded)) % 4)
                output.append(base64.b64decode(encoded).decode("utf-16-be"))
            except (ValueError, UnicodeDecodeError):
                output.append(value[amp : end + 1].decode("ascii", "replace"))
        offset = end + 1
    return "".join(output)


def _fetch_literal(data: Iterable[Any]) -> Optional[bytes]:
    """Return a literal from any FETCH response tuple, not data[0][1]."""
    for item in data:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
            return item[1]
    return None


def _read_flags(imap: imaplib.IMAP4, uid: int) -> Set[str]:
    status, data = imap.uid("FETCH", str(uid), "(UID FLAGS)")
    if status != "OK" or not data:
        raise ConnectionError(f"IMAP UID FETCH FLAGS failed for UID {uid}: {data!r}")
    flags: set[str] = set()
    saw_flags = False
    for item in data:
        raw = item[0] if isinstance(item, tuple) and item else item
        if isinstance(raw, bytes) and b"FLAGS" in raw.upper():
            saw_flags = True
            flags.update(
                flag.decode("utf-8", "replace") for flag in imaplib.ParseFlags(raw)
            )
    if not saw_flags:
        raise ConnectionError(f"IMAP FETCH response omitted FLAGS for UID {uid}")
    return flags


def get_message_flags(imap: imaplib.IMAP4, uid: int) -> Set[str]:
    """
    Get flags for a message by UID.

    Args:
        imap: Connected IMAP4_SSL object
        uid: Message UID

    Returns:
        Set of flag strings (e.g., {'\\Seen', '\\Flagged', 'ClaimedBy_a3f9k2m1'})
    """
    try:
        return _read_flags(imap, uid)
    except Exception as e:
        io.echo(f"imap_lib.get_message_flags[{uid}]: {e}", level="error")
        return set()


def delete_message_by_uid(imap: imaplib.IMAP4, uid: int) -> tuple[bool, bool]:
    """Mark one UID deleted and expunge only that UID when UIDPLUS is present.

    Returns ``(marked, expunged)``. Without UIDPLUS, the message remains
    marked ``\\Deleted`` so callers can hide it without risking a mailbox-wide
    EXPUNGE of messages deleted by another client.
    """
    if isinstance(uid, bool) or int(uid) <= 0:
        raise ValueError("a positive message UID is required")
    uid_value = int(uid)
    uid_text = str(uid_value)
    _read_flags(imap, uid_value)  # Verify that this UID still exists.
    status, data = imap.uid("STORE", uid_text, "+FLAGS.SILENT", r"(\Deleted)")
    if status != "OK":
        raise ConnectionError(
            f"IMAP UID STORE \\Deleted failed for UID {uid_value}: {data!r}"
        )

    if "UIDPLUS" not in _imap_capabilities(imap):
        return True, False
    status, data = imap.uid("EXPUNGE", uid_text)
    if status != "OK":
        io.echo(
            f"UID {uid_value} marked deleted but UID EXPUNGE failed: {data!r}",
            level="warning",
        )
        return True, False
    return True, True


def get_message_headers(
    imap: imaplib.IMAP4,
    uid: int,
) -> Dict[str, Any]:
    """
    Fetch and parse message headers for a message by UID.

    Returns dict with keys: message_id, from_addr, subject, date

    Args:
        imap: Connected IMAP4_SSL object
        uid: Message UID

    Returns:
        Dict with parsed headers, empty dict on error
    """
    try:
        status, data = imap.uid(
            "FETCH",
            str(uid),
            "(UID BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO TO SUBJECT DATE MESSAGE-ID REFERENCES)])",
        )
        if status != "OK" or not data:
            return {}

        raw_headers = _fetch_literal(data)
        if raw_headers is None:
            return {}
        msg = BytesParser(policy=email.policy.default).parsebytes(raw_headers)

        return {
            "message_id": msg.get("Message-ID", ""),
            "from_addr": msg.get("From", ""),
            "reply_to": msg.get("Reply-To", ""),
            "to": msg.get("To", ""),
            "subject": msg.get("Subject", ""),
            "date": msg.get("Date", ""),
            "references": msg.get("References", ""),
        }

    except Exception as e:
        io.echo(f"imap_lib.get_message_headers[{uid}]: {e}", level="error")
        return {}


def get_message_source(
    imap: imaplib.IMAP4, uid: int, max_bytes: int = 262144
) -> Optional[bytes]:
    """Fetch a bounded, non-seen-setting RFC822 preview by UID."""
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    try:
        status, data = imap.uid(
            "FETCH", str(uid), f"(UID BODY.PEEK[]<0.{int(max_bytes)}>)"
        )
        if status != "OK":
            return None
        return _fetch_literal(data)
    except Exception as e:
        io.echo(f"imap_lib.get_message_source[{uid}]: {e}", level="error")
        return None


CLAIM_BY_ANNOTATION = "/vendor/mcfeely/claimed-by"
CLAIM_AT_ANNOTATION = "/vendor/mcfeely/claimed-at"
CLAIM_BY_FLAG_PREFIX = "ClaimedBy_"
CLAIM_AT_FLAG_PREFIX = "ClaimedAt_"


class IMAPClaimError(RuntimeError):
    """A claim operation failed or the current user lacks required rights."""


class ClaimState:
    """Claim owner token, timestamp and the IMAP storage backend in use."""

    def __init__(
        self,
        claimed_by: Optional[str],
        claimed_at: Optional[str],
        backend: str,
    ) -> None:
        self.claimed_by = claimed_by
        self.claimed_at = claimed_at
        self.backend = backend

    @property
    def is_claimed(self) -> bool:
        return self.claimed_by is not None


def _response_bytes(data: Iterable[Any]) -> bytes:
    chunks: list[bytes] = []
    for item in data:
        if isinstance(item, bytes):
            chunks.append(item)
        elif isinstance(item, tuple):
            chunks.extend(value for value in item if isinstance(value, bytes))
    return b" ".join(chunks)


def _annotation_value(response: bytes, entry: str) -> Optional[str]:
    entry_bytes = re.escape(entry.encode("ascii"))
    pattern = re.compile(
        entry_bytes
        + rb"\s*\(\s*value\.shared\s+(NIL|\"(?:\\.|[^\"])*\")",
        re.IGNORECASE,
    )
    match = pattern.search(response)
    if not match or match.group(1).upper() == b"NIL":
        return None
    return _unquote_imap_bytes(match.group(1)[1:-1]).decode("utf-8", "replace")


def get_claim_state(imap: imaplib.IMAP4, uid: int) -> ClaimState:
    """Read claim metadata using shared Cyrus ANNOTATE or keyword fallback.

    A server that advertises ANNOTATE but denies annotation access is not
    silently downgraded: that is an ACL/configuration failure, not a feature
    absence.
    """
    if "ANNOTATE-EXPERIMENT-1" in _imap_capabilities(imap):
        status, data = imap.uid(
            "FETCH",
            str(uid),
            "(UID ANNOTATION ((/vendor/mcfeely/claimed-by "
            "/vendor/mcfeely/claimed-at) value.shared))",
        )
        if status != "OK":
            raise IMAPClaimError(f"Cyrus annotation fetch denied or failed: {data!r}")
        response = _response_bytes(data)
        return ClaimState(
            _annotation_value(response, CLAIM_BY_ANNOTATION),
            _annotation_value(response, CLAIM_AT_ANNOTATION),
            "annotate",
        )

    flags = get_message_flags(imap, uid)
    owner = next((flag[len(CLAIM_BY_FLAG_PREFIX) :] for flag in flags if flag.startswith(CLAIM_BY_FLAG_PREFIX)), None)
    timestamp = next((flag[len(CLAIM_AT_FLAG_PREFIX) :] for flag in flags if flag.startswith(CLAIM_AT_FLAG_PREFIX)), None)
    # Read pre-existing flags from the earlier format as well.
    if owner is None:
        owner = next((flag[len("ClaimedBy") :] for flag in flags if flag.startswith("ClaimedBy") and not flag.startswith(CLAIM_BY_FLAG_PREFIX)), None)
    return ClaimState(owner, timestamp, "flags")


def _quote_imap_string(value: str) -> str:
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise ValueError("IMAP annotation values may not contain control characters")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_claim_state(
    imap: imaplib.IMAP4,
    uid: int,
    owner_token: str,
    claimed_at: Optional[str] = None,
) -> ClaimState:
    """Write claim owner and timestamp, preferring shared Cyrus annotations."""
    timestamp = claimed_at or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    current = get_claim_state(imap, uid)
    if current.is_claimed:
        if current.claimed_by == owner_token:
            return current
        raise IMAPClaimError("Message is already claimed by another member")

    if current.backend == "annotate":
        values = (
            f"({CLAIM_BY_ANNOTATION} (value.shared {_quote_imap_string(owner_token)}) "
            f"{CLAIM_AT_ANNOTATION} (value.shared {_quote_imap_string(timestamp)}))"
        )
        status, data = imap.uid("STORE", str(uid), "ANNOTATION", values)
    else:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,60}", owner_token):
            raise IMAPClaimError("Claim owner token is not safe for an IMAP keyword")
        flags = f"({CLAIM_BY_FLAG_PREFIX}{owner_token} {CLAIM_AT_FLAG_PREFIX}{timestamp})"
        status, data = imap.uid("STORE", str(uid), "+FLAGS.SILENT", flags)
    if status != "OK":
        raise IMAPClaimError(f"Claim write failed: {data!r}")
    stored = get_claim_state(imap, uid)
    if stored.claimed_by != owner_token:
        raise IMAPClaimError("Claim was changed by another client during STORE")
    return stored


def clear_claim_state(imap: imaplib.IMAP4, uid: int, owner_token: str) -> bool:
    """Clear a claim only when it belongs to the requesting member."""
    current = get_claim_state(imap, uid)
    if not current.is_claimed:
        return True
    if current.claimed_by != owner_token:
        raise IMAPClaimError("Cannot unclaim a message owned by another member")

    if current.backend == "annotate":
        values = (
            f"({CLAIM_BY_ANNOTATION} (value.shared NIL) "
            f"{CLAIM_AT_ANNOTATION} (value.shared NIL))"
        )
        status, data = imap.uid("STORE", str(uid), "ANNOTATION", values)
    else:
        flags = get_message_flags(imap, uid)
        owned = [
            flag
            for flag in flags
            if flag == f"{CLAIM_BY_FLAG_PREFIX}{owner_token}"
            or flag == f"ClaimedBy{owner_token.capitalize()}"
            or flag.startswith(CLAIM_AT_FLAG_PREFIX)
        ]
        if not owned:
            return True
        status, data = imap.uid(
            "STORE", str(uid), "-FLAGS.SILENT", "(" + " ".join(owned) + ")"
        )
    if status != "OK":
        raise IMAPClaimError(f"Claim clear failed: {data!r}")
    return True


def detect_new_messages(
    current_uids: Set[int],
    stored_uids: Set[int],
) -> Set[int]:
    """
    Detect messages that are new (in current but not stored).

    Args:
        current_uids: UIDs from current mailbox state
        stored_uids: UIDs from last known state

    Returns:
        Set of new UIDs
    """
    return current_uids - stored_uids


def detect_deleted_messages(
    current_uids: Set[int],
    stored_uids: Set[int],
) -> Set[int]:
    """
    Detect messages that were deleted (in stored but not current).

    Args:
        current_uids: UIDs from current mailbox state
        stored_uids: UIDs from last known state

    Returns:
        Set of deleted UIDs
    """
    return stored_uids - current_uids


def detect_flag_changes(
    current_flags: Set[str],
    stored_flags: Set[str],
) -> Tuple[Set[str], Set[str]]:
    """
    Detect flag changes between two flag sets.

    Args:
        current_flags: Current flags on message
        stored_flags: Previously stored flags

    Returns:
        Tuple of (added_flags, removed_flags)
    """
    added = current_flags - stored_flags
    removed = stored_flags - current_flags
    return added, removed


__all__ = [
    "connect_cyrus",
    "select_mailbox",
    "get_all_uids",
    "get_message_flags",
    "get_message_headers",
    "delete_message_by_uid",
    "detect_new_messages",
    "detect_deleted_messages",
    "detect_flag_changes",
]
