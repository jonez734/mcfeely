# Tests and test history

## Tests

- [x] Fix `test_postoffice_background_task.py` — wrong `sys.path` and non-existent `casino.services.postoffice` module imports.
- [x] Add logentry integration tests for bbsengine6 Phase 5 structured format:
  - [x] `test_audit_log.py` — `TestLogentryIntegration` (8 tests).
  - [x] `test_password_integration.py` — `TestLogentryIntegration` (3 tests).
  - [x] `test_end_to_end.py` — `TestEndToEndLogentryIntegration` (6 tests).
- [x] Make `test_email_auth_integration.py` pass cleanly (31 passed, 0 warnings, 0 shutdown errors):
  - [x] Pin `generate_crypt_hash` to rounds=5000 in `src/postoffice/sasl_password.py` so passlib emits the classic 4-part `$6$<salt>$<hash>` format the tests assert on.
  - [x] Refactor `tests/test_email_auth_integration.py` to share setUp/tearDown via a `_Base` class that patches `bbsengine6.database.getpool`, eliminating the `psycopg.pool` "invalid connection option" warnings and `PythonFinalizationError` tracebacks from a real `ConnectionPool` racing interpreter finalization.
  - [x] Replace deprecated stdlib `crypt` usage in `src/mcfeely_authd/auth_verify.py` with `passlib.hash.sha512_crypt.verify` and drop the now-unused `import crypt` (and its `filterwarnings` shim) from the test file.
  - Runtime dropped from ~5.7s to 0.18s.
  - Committed as `09b027e`.

## Test harness: venv agnostic

- [x] Remove the hard-coded `/home/opencode/.venv` expectation from `tests/conftest.py`; tests use the interpreter that launches pytest.
- [x] Verify the non-integration suite with `/home/jam/.venv/bin/python`: 506 passed, 10 skipped, 49 deselected.

## Cyrus live integration status

- [x] Create a safe read-only integration module for the existing Jam account and shared mailbox. It creates/deletes no mailboxes and changes no ACLs.
- [x] Fix Python `imaplib` mailbox quoting for paths with spaces; all Postoffice selectors now use `imap_lib.select_mailbox`.
- [x] Run the live read-only integration module against the configured Cyrus path: 3 passed.
- [ ] Rerun live integration after the requested server namespace normalization to `shared/trouble`.
