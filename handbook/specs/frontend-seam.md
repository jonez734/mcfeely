# Postoffice front-end seam

> Canonical location: `handbook/specs/frontend-seam.md`.

The repository/project remains `mistermcfeely`; the package, CLI, and product
name are **Postoffice**. This document describes the current `bbsengine6.seam`
integration, including the boundary between the TUI and WebSocket adapters.

## Structure

`postoffice.domain.PostofficeDomain` owns member-facing IMAP actions. It
registers typed requests with `bbsengine6.seam.domain.Domain`, returns
`bbsengine6.seam.results.ActionResult` values, and emits typed seam events.
It does not read terminal input or print output. The TUI and WebSocket layer
adapt results to their own presentation or wire format.

The Postoffice requests are immutable dataclasses in `postoffice.requests`:

| Request | Scope | Required operation fields | Current consumer |
| --- | --- | --- | --- |
| `ListMailboxesRequest` | `imap` | `moniker` | TUI and WebSocket |
| `CheckMailRequest` | `imap` | `moniker` | WebSocket |
| `ListMessagesRequest` | `mailbox` | `moniker`, `mailbox_name`; `limit` defaults to 200 | TUI |
| `ReadMessageRequest` | `mailbox` | `moniker`, `mailbox_name`, `uid`; `max_bytes` defaults to 262144 | TUI |
| `ClaimMessageRequest` | `mailbox` | `moniker`, `mailbox_name`, `uid` | TUI |
| `UnclaimMessageRequest` | `mailbox` | `moniker`, `mailbox_name`, `uid` | TUI |
| `DeleteMessageRequest` | `mailbox` | `moniker`, `mailbox_name`, `uid` | TUI |
| `ReplyMessageRequest` | `mailbox` | `moniker`, `mailbox_name`, `uid`, `body` | TUI |

`LoginRequest` is supplied by `bbsengine6.seam.requests` and is also handled
by `PostofficeDomain`. The WebSocket auth adapter sends it to the domain;
successful login then registers the authenticated member in its session.

## Result and event contract

Handlers return `ActionResult` with `ok`, `code`, `message`, and `data`.
Expected failures are represented as refusals with a stable seam `ErrorCode`;
unexpected backend failures are logged and returned as generic service errors,
not raw exception text. The caller should branch on `ok` and inspect `code`;
it should not infer success from a non-empty `data` field.

`PostofficeDomain.request()` emits an `ok` or `error` `Event` when a result has
a message. Its scope is the mailbox for mailbox requests, otherwise the
request scope; the event actor is the request moniker. A successful claim or
unclaim also emits `claim_changed` with the mailbox scope, actor, UID, claimed
state, obfuscated claimant value, and claim timestamp. The TUI subscribes to
these events and renders their text; front ends must not mutate claim state
based on an event alone—the request result is authoritative for the action.

Domain IMAP connections are authenticated as the requested member and are
logged out (or shut down if logout fails) after the operation. Mailbox listing
and message reads therefore remain subject to the member's Cyrus ACLs.
Message listing and reading select mailboxes read-only and use UIDs. The
requested list limit is clamped to 1–200; message source fetching is bounded,
and only plain-text body content is returned for display.

## TUI adapter

Postoffice TUI navigation uses `bbsengine6.menu_next` through the shared
`postoffice.tui.menu` helpers:

- `read_line_menu()` wraps `read_menu(mode="line")` and binds the active
  Postoffice args to `inputstring`. It is used for the main menu, Cyrus admin,
  project aliases, address/domain management, password management, and
  categorical choices such as delivery and password type. Typed `?` or `help`
  opens a paused help screen; F1 displays the generated menu help text.
- `read_listbox_items()` wraps `read_menu(mode="listbox")` for selecting
  addresses, domains, shared mailboxes, and messages. It pages rows with unique
  single-character shortcuts and explicit next/previous/cancel choices; a
  selected row is returned through `Choice.result`. It adds no Help row: a
  temporary bottombar fragment advertises `?` and F1, and both keys invoke the
  help screen before the listbox redraws.
- Message list/read/reply/delete/claim operations use typed domain requests.
  The action prompt is an explicit line menu for reply, delete, claim/unclaim,
  or back. Delete is UID-scoped and uses `UID EXPUNGE` only when Cyrus advertises
  UIDPLUS; it never runs mailbox-wide EXPUNGE. Replies preserve message threading
  headers and use a configured SMTP relay.
- Dates are formatted through `postoffice.dates.format_datestamp()`, which
  parses the source value to `datetime` before calling
  `bbsengine6.util.datestamp()`.

Scalar input remains outside menus: text and IDs use `inputstring`, yes/no
confirmations use `inputboolean`, and secrets use masked `inputpassword`.
Password prompts must never be embedded in menu options. The initial mail UI
supports listing, reading, replying, deleting, and claim/unclaim; new-message
composition, reply-all, and forwarding remain outside this release. The legacy
`PasswordManager` TUI uses the same menu adapter if invoked, although it is not
currently wired into the main CLI.

## WebSocket adapter and current limits

`postoffice.api.handler.MailboxServiceHandler` currently exposes only these
mail operations over WebSocket:

| Incoming `type` | Domain request | Wire response |
| --- | --- | --- |
| `list_mailboxes` | `ListMailboxesRequest` | `mailbox_list` or `error` |
| `check_mail` | `CheckMailRequest` | `mail_check_result` |
| `mailbox_status` | No IMAP domain request; reads poller status | `mailbox_status` |

The WebSocket adapter runs blocking domain calls in `asyncio.to_thread`.
Listing and check-mail require a registered session. List-message,
read-message, claim, unclaim, delete, and reply requests are handled by the
shared domain but are **not currently registered as WebSocket wire messages**;
they are used by the TUI. Do not document them as remotely available until a
wire contract and tests are added.

Address and bank messages also remain separate API handlers rather than
Postoffice mail-domain requests. Bank operations use `bbsengine6.bank.access`
for per-session account authorization. This is an explicit current boundary,
not a reason to route unrelated account operations through the IMAP domain.

## Test expectations

Domain tests should verify typed request dispatch, `ActionResult` fields,
member-authenticated connections and cleanup, read-only UID behavior, bounded
message content, and emitted events. `tests/test_menu_next_tui.py`,
`tests/test_message_interface.py`, and `tests/test_tui_functional.py` pin the
menu helper contract, line/listbox selection, aliases, paging, cancellation,
sysop-only options, and safe secret prompting. API tests should verify
authentication, wire response shapes, and that unimplemented wire operations
remain unregistered. Bank handler tests cover own-account access, cross-account
denial, sysop access, validation boundaries, and actor attribution.

Run the local contract tests with:

```bash
PYTHONPATH=src python3.12 -m pytest -q \
  tests/test_postoffice_domain.py \
  tests/test_menu_next_tui.py \
  tests/test_message_interface.py \
  tests/test_tui_functional.py \
  tests/test_bank_handler.py \
  tests/test_postoffice_manual_check.py
```
