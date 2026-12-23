# Architecture and cross-project coupling

## Restructure

- [x] Restructure Postoffice to match casino: instead of `postoffice.service`, use `postoffice.services.<something>` [2026-06-24, `280db83`].

### Restructure plan (services package) — historical, kept for reference

The plan below described the intended 7-file layout. The actual shipped layout
used 8 files (`__init__, check_mail, claim, config, mailbox_poller, message,
postoffice_client`); the renames `notification.py` → `message.py` (commit
`644e996`) and the addition of `postoffice_client.py` as a peer to the
top-level `imap_client.py` (commit `79e675e`) diverged from the plan. The full
migration map is now in `src/postoffice/services/__init__.py` lines 5–15.

The plan below is retained as a historical record of design intent; the work it
describes has been completed.

Replace `src/postoffice/service.py` with a `src/postoffice/services/` package
that follows casino's `casino/services/{table,player,bank,game,poker}.py`
pattern (one cohesive capability per module). Hard-cut over — no shim, no
backward-compat re-exports of the old module path.

#### Final layout (planned)

```text
src/postoffice/services/
├── __init__.py        # re-exports + get_service() singleton + POSTOFFICE_CHANNEL + reset_service()
├── config.py          # MailboxConfig + load_mailboxes(cfg)
├── imap_client.py     # count_unseen, fetch_envelopes, extract_preview (service-shaped wrappers)
├── notification.py    # build_email_payload, notify_new_messages, message_send
├── mailbox_poller.py  # MailboxPoller (start/stop/_poll_loop/_poll_all_mailboxes)
├── check_mail.py      # async check_mail(moniker) -> dict
└── claim.py           # claim_message + unclaim_message (combined, thin wrappers)
```

`claim.py` is a single combined module (not split into `claim.py` + `unclaim.py`)
because the two functions are tightly coupled: they share
`message_client.format_claim_flag` and `message_client.get_obfuscate_secret`,
and each is only ~30 lines. Splitting them across two files would be artificial.

#### Symbol migration map (planned)

| Old location | New home |
|---|---|
| `service.py::MailboxConfig` | `services/config.py::MailboxConfig` |
| `service.py::PostofficeService.__init__/_load_mailboxes` | `services/config.py::load_mailboxes` + `services/__init__.py::get_service` |
| `service.py::PostofficeService.start/stop/_poll_loop/_poll_all_mailboxes/_check_mailbox` | `services/mailbox_poller.py::MailboxPoller` |
| `service.py::_check_mailbox_sync/_check_mailbox_count` | `services/imap_client.py::count_unseen/fetch_envelopes` |
| `service.py::_process_message_envelope/_notify_new_messages` | `services/notification.py::build_email_payload/notify_new_messages` |
| `service.py::handle_check_mail` | `services/check_mail.py::check_mail` |
| `service.py::POSTOFFICE_CHANNEL` | `services/__init__.py::POSTOFFICE_CHANNEL` |
| `service.py::_service_instance/get_postoffice_service/start_postoffice_service/stop_postoffice_service` | `services/__init__.py` |
| `imap_client.py::claim_message/unclaim_message` (module-level funcs) | `services/claim.py::claim_message/unclaim_message` (thin wrappers) |

#### Internal callers to update (planned)

- `src/postoffice/api/handler.py:17,134,136,138,155,160,176,195` → switch to
  `from postoffice.services import get_service, check_mail` and replace
  `service.handle_check_mail(moniker)` with `await check_mail(moniker)`.

#### Tests to update (planned)

- `tests/test_postoffice_service.py` — `from postoffice.service import …` →
  `from postoffice.services import MailboxConfig, MailboxPoller, get_service`;
  `PostofficeService` → `MailboxPoller`; `_service_instance` → `reset_service()`.
- `tests/test_postoffice_config.py` — same import migration.
- `tests/test_postoffice_imap_polling.py` — `patch("postoffice.service.message_send")`
  → `patch("postoffice.services.notification.message_send")`;
  `PostofficeService._check_mailbox_sync` → `imap_client.count_unseen` etc.
- `tests/test_postoffice_notification.py` — same `message_send` patch path
  migration; `_process_message_envelope` → `notification.build_email_payload`.
- `tests/test_postoffice_manual_check.py` — `service.handle_check_mail(moniker)`
  → `await check_mail(moniker)`.
- `tests/test_postoffice_background_task.py` — `PostofficeService` →
  `MailboxPoller`; module-level `postoffice_module._service_instance = None` →
  `reset_service()`.
- `tests/test_postoffice_channel.py` — `POSTOFFICE_CHANNEL` import path.

#### Execution steps (planned)

1. Create `src/postoffice/services/` package (7 files).
2. Update `src/postoffice/api/handler.py`.
3. Update 7 test files.
4. Delete `src/postoffice/service.py`.
5. Verify no residual `postoffice.service` references anywhere.
6. Run `pytest tests/ -v` and `ruff check src/postoffice`.

#### Constraint

- Postoffice must not reference casino. Confirmed pre-restructure: zero
  `casino.*` imports in `src/postoffice/`. The new services package introduces
  no new casino coupling.

## Cross-project: casino ↔ Postoffice coupling

- [x] Short term (option 3 — smallest diff) [resolved 2026-06-24, `280db83`]
  - `casino/src/casino/api/handler.py:1281` no longer hard-imports
    `postoffice.service` (verified 2026-10-09: `grep -nE
    "get_postoffice_service|postoffice\.service" casino/src/` returns no
    live-source matches; only `casino/src/build/lib/...` matches are stale
    build artifacts). The 40 `ModuleNotFoundError` failures in `make test-unit`
    are gone.
  - The `service.py` → `services/` split on the Postoffice side removed the
    import path that was being looked up. No casino source change was required;
    the failures resolved automatically when the Postoffice side deleted
    `service.py`.
- [ ] Long term (option 1 — preferred) — see below; deferred.

`casino/src/casino/api/handler.py:1281` previously hard-imported
`postoffice.service.get_postoffice_service` so the casino BED `MessageRouter`
could register a `check_mail` service that asks the IMAP poller "any new mail
for this player?" This made the casino test suite depend on a working Postoffice
install, and was the root cause of the 40 pre-existing
`ModuleNotFoundError: No module named 'postoffice.service'` failures in
`make test-unit` while the restructure above was in flight.

### Short term (option 3 — smallest diff)

- [ ] After `## Restructure` lands, update the casino import:

  ```python
  # casino/src/casino/api/handler.py:1281
  from postoffice.services import get_postoffice_service
  ```

  (or whatever the final public name is in the restructured package). Confirm
  casino's 40 failing tests go green.

### Long term (option 1 — preferred)

The hard import is a layering smell. Casino's router shouldn't know about IMAP
at all. Preferred end state:

- [ ] Move `PostofficeServiceHandler` (casino/api/handler.py:1276–1308) and its
  registration (handler.py:1331, 1365) out of casino into `mistermcfeely`'s
  BED-side adapter layer (e.g. `postoffice.api.bed_handler`).
- [ ] The casino `MessageRouter` should accept a `check_mail` handler via
  constructor injection (or a small `register_service(name, handler)` extension
  point) instead of constructing it inline. Mistermcfeely then wires the real
  Postoffice handler at server boot.
- [ ] Once that's in, remove `postoffice` from casino's install requirements
  entirely. `make test-unit` in the casino repo should pass with `postoffice`
  not installed.

### Tracked test failures (cleared by the option-3 step)

These are the casino tests that failed because of the old `postoffice.service`
import; they should stay green after the restructure + import update:

- `casino/tests/test_api.py::TestIntegration::test_full_auth_flow`
- `casino/tests/test_server.py::TestServerMocked::test_connect_and_auth`
- `casino/tests/test_server.py::TestServerMocked::test_invalid_message`
- `casino/tests/test_server.py::TestServerMocked::test_list_tables`
- `casino/tests/test_server.py::TestServerMocked::test_ping_pong`
- `casino/tests/test_channel_integration.py::TestChannelSubscriptionIntegration` (11 tests)
- `casino/tests/test_member_services.py::TestMemberServicesBED` (5 tests)
- `casino/tests/test_player_observer.py::TestPlayerAndObserver` (2 tests)
- `casino/tests/test_postoffice_channel.py` (7 tests)
- `casino/tests/test_postoffice_service.py` (10 tests)
- `casino/tests/test_postoffice_imap_polling.py` (10 tests)
- `casino/tests/test_postoffice_manual_check.py` (7 tests)
