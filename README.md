# Postoffice: Cyrus-compatible IMAP client

This repository is named `mistermcfeely`; its Python package, executable,
and documentation use the name **Postoffice**. Postoffice is an IMAP client
for member-authenticated access to Cyrus shared mailboxes, with BBS Engine
integration for claim events and notifications.

**⚠️ IMPORTANT:** All database functions in this project use the bbsengine6 **kwargs pattern for connection management. See [CONN_POOL_PATTERN.md](./CONN_POOL_PATTERN.md) for details.

## Overview

**Purpose:** Let BBS members list, read, reply to, delete, and claim mail in Cyrus mailboxes using their own IMAP identities and Cyrus ACLs.

**Key Features:**
- **Cyrus IMAP integration** - List, read, reply, delete, and claim messages in user and shared mailboxes
- **BBS Engine member system** - Users are looked up from `engine.__member`
- **SYSOP flag detection** - Auto-detect sysop users via `engine.map_member_flag`
- **Message claims** - Prefer shared Cyrus ANNOTATE values, with an IMAP keyword fallback when ANNOTATE is not advertised
- **Shared mailboxes** - Multiple users can access team mailboxes
- **Message routing** - events fire via `bbsengine6.message.send` for consumption by other systems

## Database Schema

### Tables

| Table | Schema | Purpose |
|-------|--------|---------|
| `postoffice.__address` | postoffice | Individual user mailboxes (user.jam) |
| `postoffice.mailbox_password` | postoffice | Mailbox authentication passwords |
| `postoffice.shared_mailbox` | postoffice | Shared team mailboxes (shared/support) |
| `postoffice.sasl_password` | postoffice | SHA-512 crypt hashes for independent IMAP/SMTP authentication |
| `postoffice.__message` | postoffice | Message claim metadata and event tracking |

### Member Integration

Users are stored in `engine.__member` and their sysop status is checked via `engine.map_member_flag`:

```sql
-- Check if user has SYSOP flag
SELECT value FROM engine.map_member_flag 
WHERE moniker = 'jam' AND name = 'SYSOP';
-- Returns True if jam is a sysop
```

## Usage

### Command Line

```bash
# Start the interactive menu (auto-detects user from OS login)
python -m postoffice

# Specify user manually
python -m postoffice --loginid jam

# Access account management (requires SYSOP flag or --issuperuser)
python -m postoffice accounts --issuperuser

# Check IMAP connectivity
python -m postoffice imap-check --verbose

# Install/verify Postoffice database schema migrations and exit
postoffice --install
```

`--install` runs the normal database startup migrations and exits without
opening the interactive menu. It creates missing tables, including
`postoffice.sasl_password`, creates the configured passwordless Cyrus SQL role
when needed, and applies its least-privilege grants from packaged SQL. It must
connect as a PostgreSQL superuser. Existing databases must first have the BBS
Engine `engine.__member.accountexpires` migration
(`sql/008_add_member_accountexpires.sql`); install stops before role creation
and Postoffice DDL if that prerequisite is missing. It also requires the
engine-level `engine.member_is_approved(text)` helper from bbsengine6 startup.
Cyrus approval checks use that reusable SECURITY DEFINER function rather than
the legacy `engine.__member.approved` column. The helper uses the
canonical `APPROVED` flag; expiry is read directly from `engine.__member`, so
the Cyrus query does not require the member view to expose `accountexpires`.
The engine helper owner needs only `SELECT (moniker)` on the view. It
does not install system
configuration files; that separate operation is `postoffice install-postoffice`.

Connections verify the Cyrus certificate and hostname by default. For a
private CA, configure `cafile` or `capath`; the checker also supports:

```bash
# Trust an additional CA in a PEM file
python -m postoffice imap-check --cafile /etc/pki/cyrus-imapd/cyrus-imapd-ca.pem

# Trust CAs in a c_rehash directory
python -m postoffice imap-check --capath /etc/pki/tls/certs

# Skip TLS verification entirely (DEV ONLY — prints a warning)
python -m postoffice imap-check --insecure
```

See [`handbook/specs/imap-checker-readme.md`](./handbook/specs/imap-checker-readme.md)
for the full reference.

### Runtime IMAP TLS (TUI, poller, services)

Runtime connections use verified TLS. Configure defaults in the packaged
`postoffice/postoffice.json` (source: `src/postoffice/postoffice.json`) or in
Bed's deployment config. An explicit `POSTOFFICE_CONFIG_FILE` may select
another JSON file; do not disable verification just to trust a private CA:

```json
{
  "postoffice": {
    "imap_host": "cyrus.example.com",
    "imap_port": 993,
    "imap_cafile": "/etc/pki/postoffice/cyrus-ca.pem",
    "mailboxes": [
      {
        "host": "cyrus.example.com",
        "username": "postoffice-poller",
        "password": "...",
        "mailbox": "shared/support",
        "recipients": ["support-team"]
      }
    ]
  }
}
```

For development only, explicitly disable verification for runtime
connections:

```bash
python -m postoffice --accept-self-signed tui
```

`accept_self_signed` defaults to `false`; setting it to `true` or using
`--accept-self-signed` is vulnerable to man-in-the-middle attacks and is
for development only. Port 143 connections require STARTTLS before login.

### User Detection

The system automatically detects the current user by:

1. First checks `--loginid` argument if provided
2. Falls back to `bbsengine6.member.getcurrentmoniker()` which:
   - Uses `util.getcurrentloginid()` to get OS login name
   - Looks up `loginid` in `engine.__member` table
   - Returns the member's `moniker`

**Example:** If your OS user is `jam` and `engine.__member` has `loginid='jam'` pointing to `moniker='jam'`, you're automatically logged in.

### SYSOP Detection

When accessing account management:

1. If `--issuperuser` is passed, skip prompt
2. Otherwise, check `engine.map_member_flag` for SYSOP flag
3. If user has SYSOP flag, prompt: "Administer postoffice? [Y/N]: "
4. If user declines, exit gracefully

## Configuration

### Environment Variables

```bash
# Required: Encryption key for password storage
export POSTOFFICE_PASSWORD_KEY="$(openssl rand -base64 32)"

# Optional: opaque shared-mailbox claim identifiers
export POSTOFFICE_OBFUSCATE_SECRET="your-shared-secret-key-here"
# Legacy MCFEELY_OBFUSCATE_SECRET remains accepted during migration.
```

### Database Configuration

Default database is `zoid6test` (testing mode). Override with:

```bash
python -m postoffice --databasename postoffice --databasehost localhost
```

### SMTP Replies

Replies use a separately configured SMTP relay; IMAP/Cyrus alone cannot deliver
outbound mail. Add a `smtp` section to package-data `postoffice/postoffice.json`
(or an explicit `POSTOFFICE_CONFIG_FILE` override) or provide the matching
`POSTOFFICE_SMTP_*` variables:

```json
{
  "postoffice": {
    "smtp": {
      "host": "smtp.example.test",
      "port": 587,
      "username": "jam@example.test",
      "starttls": true,
      "from_address": "jam@example.test",
      "cafile": "/etc/pki/postoffice/smtp-ca.pem"
    }
  }
}
```

No SMTP password belongs in this file or on the command line. When `username`
is configured, Postoffice retrieves the member's outbound password through its
encrypted password service. If `from_address` is omitted, the member's BBS
email address is used. Remote SMTP requires verified TLS; plaintext is allowed
only for a loopback relay explicitly configured with `starttls: false`. The
Postfix service on the current development host is inactive, so live replies
require an active local MTA or a reachable configured relay.

## Architecture

## First-release scope

Postoffice supports **listing, reading, replying, deleting, and claiming or
unclaiming messages**. Interactive IMAP sessions log in as the BBS member, so
Cyrus ACLs enforce access. Replies require a configured SMTP relay; new-message
composition, reply-all, and forwarding remain out of scope. Deletes use UIDs
and `UID EXPUNGE` only when UIDPLUS is available; otherwise Postoffice marks
only that UID `\Deleted` and never runs mailbox-wide EXPUNGE. Cyrus ANNOTATE is
preferred when advertised and authorized; custom IMAP keywords are used only
when ANNOTATE is absent. Permission failures are shown, never bypassed by
switching storage backends.

### Data Flow

```
User runs postoffice
    ↓
Detect user (--loginid or getcurrentmoniker)
    ↓
Check SYSOP flag in engine.map_member_flag
    ↓
If SYSOP, prompt for admin access
    ↓
CyrusAdmin TUI or MessageInterface TUI
    ↓
Manage mailboxes via IMAP
    ↓
Store metadata in PostgreSQL
```

### Modules

| Module | Purpose | Status |
|--------|---------|--------|
| `__main__.py` | Postoffice CLI entry point and command routing | ✅ Complete |
| `cyrus_admin.py` | Cyrus account and shared mailbox administration | ✅ Complete |
| `message_interface.py` | Member-authenticated mailbox reading and claims | ✅ Complete |
| `startup.py` | Encryption key and schema init | ✅ Complete |
| `imap_checker.py` | IMAP connectivity diagnostics | ✅ Complete |

## Testing

### Dependencies

```bash
# Install the Postoffice package dependencies and pytest
python -m pip install . pytest
```

### Run Tests

```bash
# Local unit tests (no production/live Cyrus server required)
PYTHONPATH=src python -m pytest -q -m "not integration" \
  --ignore=tests/test_cyrusperms.py

# Specific test file
python -m pytest tests/test_imap_client.py -v

# With coverage
python -m pytest tests/ --cov=postoffice --cov-report=term-missing
```

### Verify Database Access

```python
python -c "
from bbsengine6 import database
import argparse
parser = argparse.ArgumentParser()
defaults = {'databasename': 'zoid6test', 'databasehost': '127.0.0.1', 'databaseport': 5432}
database.buildargdatabasegroup(parser, defaults)
args = parser.parse_args([])
pool = database.getpool(args)
with database.connect(args, pool=pool) as conn:
    with database.cursor(conn) as cur:
        cur.execute('SELECT COUNT(*) as cnt FROM public.__message')
        print(f'Messages: {cur.fetchone()[\"cnt\"]}')"
```

## Postoffice documentation

For current Cyrus client behavior, see [`handbook/specs/cyrus-imap.md`](./handbook/specs/cyrus-imap.md). The shared TUI/API seam contract is in [`handbook/specs/frontend-seam.md`](./handbook/specs/frontend-seam.md). For connection diagnostics and Cyrus administration references, see [`handbook/specs/imap-checker-readme.md`](./handbook/specs/imap-checker-readme.md) and [`handbook/specs/cyrus-admin-readme.md`](./handbook/specs/cyrus-admin-readme.md). Task checklists are indexed in [`handbook/todo/`](./handbook/todo/README.md).

## Implementation Status

### ✅ Completed

- CLI with menu and account management modes
- User detection from OS login via `getcurrentmoniker()`
- SYSOP flag detection from `engine.map_member_flag`
- Interactive prompt for admin access
- Account creation (engine.__member + postoffice.__address)
- Shared mailbox management
- Message claim tracking in `public.__message`
- Screen initialization with termios error handling
- Terminal cleanup on exit (INTR/EOF)

### 🔮 Future Enhancements (Optional)

- IDLE-based IMAP monitoring
- Full integration testing with real Cyrus server
- Production metrics and observability

## References

- [Cyrus IMAP Documentation](https://www.cyrusimap.org/)
- [Python IMAP Documentation](https://docs.python.org/3/library/imaplib.html)
- [bbsengine6 Documentation](https://github.com/anomalyco/bbsengine6)
