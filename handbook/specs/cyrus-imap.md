# Postoffice and Cyrus IMAP

> Canonical location: `handbook/specs/cyrus-imap.md`.

The repository/project remains **`mistermcfeely`**. The Python distribution,
import package, executable, and documentation brand are **Postoffice**.

This document describes the current IMAP contract: member-authenticated mailbox
listing, read-only message viewing, UID-scoped deletion, and shared-message
claim/unclaim. Replies are sent through a separately configured SMTP relay; new
message composition, reply-all, and forwarding are not implemented.

## Connection and identity

- Interactive TUI sessions authenticate to Cyrus as the BBS member. The member's
  inbound IMAP password is read through Postoffice's password service and is
  separate from the shell password; the member moniker is the default login name.
- Shared-folder visibility and permissions are enforced by Cyrus ACLs. Postoffice
  must not substitute a shared service login for an interactive member.
- TLS certificate and hostname verification are enabled by default. Prefer implicit
  TLS on port 993. Port 143 is supported only when STARTTLS is advertised and
  negotiated before login.
- A private CA should be configured with `imap_cafile` or `imap_capath`. The
  `accept_self_signed` option and `--accept-self-signed` switch disable verification
  and are for isolated development only.
- The background poller, when enabled, has a separate configured account. Its
  recipients must be explicit; an empty or absent recipient list disables
  polling for that mailbox and never implies an `@everyone` broadcast.

Example client settings in package-data `postoffice/postoffice.json` (source:
`src/postoffice/postoffice.json`) or Bed's deployment config:

```json
{
  "postoffice": {
    "imap_host": "cyrus.example.test",
    "imap_port": 993,
    "imap_use_ssl": true,
    "imap_cafile": "/etc/pki/postoffice/cyrus-ca.pem",
    "mailboxes": [
      {
        "host": "cyrus.example.test",
        "username": "postoffice-poller",
        "password": "<configured secret>",
        "mailbox": "shared/support",
        "recipients": ["support-team"]
      }
    ]
  }
}
```

The interactive client uses `imap_host`, `imap_port`, TLS settings, and the current
member's credentials. The separate `mailboxes` entries configure background checks;
they do not become interactive user credentials.

## Background BBS message delivery

For each configured poller mailbox with recipients, Postoffice sends one BBS
message per fetched email using the `postoffice.email` message type through
`bbsengine6.message.send(message_type=..., ...)`. The recipient list is explicit;
Postoffice does not infer a broadcast audience. An empty recipient list skips
that mailbox. Fetched UIDs are marked `\\Seen` only after every corresponding BBS
message has been queued; if any send fails, the UIDs remain unseen for retry.

## Cyrus admin identity

The `postoffice.admin_moniker` key in package-data
`postoffice/postoffice.json` selects the Cyrus `admins:` principal.
`POSTOFFICE_ADMIN_MONIKER` overrides it for a one-time render. The configured
moniker is `jam`, which will remain the Cyrus admin as it is promoted to
production; ensure its account stays enabled, approved, and unexpired.
The install renderer places this value into Cyrus's `imapd.conf` because Cyrus
does not read the Postoffice JSON file directly. This server-admin identity is
separate from the Postoffice TUI's BBS `issysop` authorization.

Minotaur uses Cyrus SASL SQL auxprop through a PostgreSQL Unix socket with peer
authentication (`cyrus` OS user mapped to the read-only `cyrus_sasl` DB role).
The SQL query requires an enabled hash, zoid6's canonical `APPROVED` member
flag, and an unexpired account. It reads the flag through the reusable
bbsengine6 `engine.member_is_approved(text)` SECURITY DEFINER function rather
than the legacy `engine.__member.approved` boolean column. Deploy and run the
updated bbsengine6 startup before Postoffice install so the helper exists.
The `sasl-password set` command prompts without echo when `--password` is
omitted; `scripts/set_sasl_password.py` is the OpenSSL-backed reusable option.
Do not put a live password in argv or chat. Configuration is deployed
through `zoidlan/minotaur/cyrus/Makefile`; install/daemon-reload and Cyrus
restart are separate actions.

## IMAP behavior

- Discover visible folders using `LIST`; do not assume that `INBOX` is the only
  mailbox or hard-code a Cyrus shared-folder namespace.
- Browse and mutate messages using UIDs, not sequence numbers. Record `UIDVALIDITY`
  when associating local state with a mailbox.
- Fetch headers with `BODY.PEEK[HEADER.FIELDS ...]` and message previews with a
  bounded `BODY.PEEK[]` request. Browsing does not mark a message `\Seen`.
- Delete with `UID STORE +FLAGS.SILENT (\Deleted)` and use `UID EXPUNGE <uid>`
  only when Cyrus advertises UIDPLUS. Never issue mailbox-wide EXPUNGE from
  Postoffice; without UIDPLUS, the message remains marked for later expunge.
- Inspect every command's status and distinguish an empty mailbox from a failed
  `LIST`, `SELECT`, `SEARCH`, `FETCH`, or `STORE` operation.
- Email text is untrusted. Terminal control characters and BBS formatting commands
  are removed or escaped before display.

## Shared-mailbox ACLs

Cyrus ACL rights determine what each member can do:

| Right | Postoffice operation |
| --- | --- |
| `l` | See the mailbox in listings |
| `r` | Select/read/fetch messages |
| `s` | Set the member's `\Seen` state |
| `w` | Write custom IMAP keywords (claim fallback) |
| `n` | Write shared message annotations; `r` is also required |

The client uses `MYRIGHTS` where useful and reports denied operations. An ACL failure
must never trigger a fallback that bypasses Cyrus authorization.

## Claim storage

Postoffice prefers the Cyrus `ANNOTATE-EXPERIMENT-1` capability from RFC 5257. It
stores shared claim owner and timestamp values under the existing data paths:

- `/vendor/mcfeely/claimed-by`
- `/vendor/mcfeely/claimed-at`

Those paths are retained for existing data compatibility; they are not the product
name. If Cyrus does not advertise ANNOTATE, Postoffice uses its custom IMAP keyword
fallback. If ANNOTATE is advertised but an operation is denied, Postoffice reports
the denial rather than silently switching providers. Interactive claim operations
are serialized through a PostgreSQL advisory lock keyed by mailbox, UIDVALIDITY, and
UID; the Cyrus write remains the durable claim record.

The old example code using the legacy `GETANNOTATION`/`SETANNOTATION` methods is
historical. Use UID FETCH/STORE ANNOTATION operations. The checked-in Cyrus annotation
definition files predate the current Cyrus configuration format and have not yet
been validated against a live server; verify them against the exact Cyrus version
before installing them. Do not copy the historical configuration examples without
that validation.

## Reply delivery

Reply headers use `Reply-To` when present, otherwise the original `From`; the
reply preserves `In-Reply-To` and `References`. Replies require an SMTP relay
configured under `postoffice.smtp` or through `POSTOFFICE_SMTP_*` settings. The
member's configured email address is the default From address. If SMTP
authentication is enabled, Postoffice retrieves the member's outbound secret
through its encrypted password service. The SMTP password is not accepted on
the command line. Replies cannot be delivered until a local MTA or remote relay
is active and configured.

## Tests and deployment boundary

Unit tests use IMAP/SMTP protocol fakes and cover TLS defaults, STARTTLS
negotiation, UID operations, safe deletion, reply headers, claim ownership,
fallback behavior, and timestamps.
Live Cyrus integration must use a dedicated non-production server/account/mailbox.
No live Cyrus test target is available in the current development environment, so
the deployment-specific ANNOTATE definition and ACL behavior remain to be verified
there.

Run the focused tests from the project directory with:

```bash
PYTHONPATH=src python3.12 -m pytest -q \
  tests/test_cyrus_imap_client.py \
  tests/test_imap_lib.py \
  tests/test_message_interface.py \
  tests/test_postoffice_imap_polling.py
```

Additional references:

- [Cyrus IMAP documentation](https://www.cyrusimap.org/3.12/)
- [Cyrus ACL rights](https://www.cyrusimap.org/3.12/imap/reference/admin/access-control/rights-reference.html)
- [RFC 5257: ANNOTATE](https://www.rfc-editor.org/rfc/rfc5257.html)
- [Python `imaplib`](https://docs.python.org/3/library/imaplib.html)
