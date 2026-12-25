# Cyrus IMAP and Postoffice mailbox access

The project/repository name remains `mistermcfeely`; package, CLI, and
documentation branding use `postoffice`. The first usable client supports
member-authenticated reading and claiming of shared mailboxes. It prefers
Cyrus shared ANNOTATE values and falls back to IMAP keywords only when the
capability is unavailable (never to bypass an ACL denial). No production
Cyrus configuration is changed as part of implementation.

## Postoffice IMAP client for Cyrus

- [x] Audit the existing IMAP/config/package paths.
- [x] Prepare a safe read-only Cyrus integration test that assumes the existing `jam` account and canonical `shared/trouble`; it never creates/deletes mailboxes or changes ACLs.
- [x] Consolidate IMAP connections with verified TLS, explicit STARTTLS support, timeouts, and reliable cleanup.
- [x] Implement consistent mailbox listing and safe read-only UID-based message browsing.
- [x] Implement Cyrus ANNOTATE claims with tested keyword fallback and ACL-aware errors.
- [x] Integrate the client with the Postoffice TUI and remove unsafe/inconsistent claim/read paths.
- [x] Make polling and BBS message delivery lifecycle-safe, UID-based, and retryable.
- [x] Add unit coverage for IMAP, domain, TUI, polling, and claims.
- [x] Run the authenticated, read-only integration test as `jam` — 3 passed against the then-visible `Shared Folders/shared/trouble` path. No Cyrus admin credential is needed.
- [x] Verify the built wheel includes Postoffice subpackages and declared dependencies.
- [x] Finish user/operator docs branding review, preserving the `mistermcfeely` project identity and legacy data identifiers; label older proposal material as historical.
- [x] Document the current `bbsengine6.seam` domain and frontend adapter boundary in [`../specs/frontend-seam.md`](../specs/frontend-seam.md).

## Current Cyrus mailbox setup

The user reports running the initial setup successfully. `jam` is a personal
account; `trouble` is the shared mailbox. Do not store passwords or credentials
in this file.

- [x] Start/check the Cyrus service and verify its configured namespace.
- [x] Create `user/jam` if its personal mailbox did not already exist.
- [x] Create the shared mailbox using the original internal Cyrus name `shared/trouble`.
- [x] Remove the broad `anyone` ACL from the shared mailbox.
- [x] Grant `jam` `lrswn` for list/read/seen, claim-keyword fallback, and ANNOTATE access.
- [x] Verify the mailbox list and ACLs with `cyradm`.

## Normalize the client-visible shared mailbox path

Cyrus currently lists the existing mailbox to Jam as `Shared Folders/shared/trouble`.
The desired client-visible path is `shared/trouble`. The repository example
configuration already sets `sharedprefix: shared`, but the live
`/etc/imapd.conf` did not. Cyrus derives the client-visible name from both the
shared namespace prefix and the internal mailbox name; changing only the
prefix would risk producing `shared/shared/trouble`.

- [ ] Before changing anything, use the Cyrus admin namespace to confirm there is no internal mailbox named `trouble` that would collide with the rename.
- [ ] In a maintenance window, rename the existing internal mailbox from `shared/trouble` to `trouble` using Cyrus `RENAME`/`renamemailbox`; do not delete/recreate it, so messages and ACLs are retained.
- [ ] Set `sharedprefix: shared` in the active `/etc/imapd.conf` and ensure the alternate namespace is enabled.
- [ ] Restart Cyrus so new sessions use the updated namespace.
- [ ] Verify `lam trouble` retains Jam's `lrswn` ACL and Jam's IMAP `LIST` exposes exactly `shared/trouble`.
- [ ] Rerun the authenticated Postoffice integration test; its default mailbox path is now `shared/trouble`.

## Live Cyrus verification

- [x] Confirm the user's Cyrus service is active and IMAPS is reachable as `minotaur:993`.
- [x] Verify the TLS certificate and hostname with `/etc/pki/cyrus-imapd/cyrus-imapd-ca.pem`; the certificate is valid for `minotaur`/`minotaur.lan`, not `localhost`.
- [x] Determine the current visible path from Jam's IMAP `LIST`: `Shared Folders/shared/trouble`.
- [x] Confirm the server greeting is Cyrus 3.12.4 and it advertises `ANNOTATE-EXPERIMENT-1` (no authentication or mailbox changes in this probe).
- [x] Run `PYTHONPATH=src python3.12 -m pytest -q tests/test_cyrus_imap_client.py tests/test_imap_lib.py` — 58 passed.
- [x] Fix mailbox quoting for names with spaces across IMAP selection paths; verify the full non-integration suite with `/home/jam/.venv/bin/python` — 506 passed, 10 skipped.
- [x] Check the active auth path: Cyrus uses `saslauthd` with the `imap` PAM service, whose stack uses `pam_unix`; Jam's IMAP password is the local Unix password, shared with any other services using that account.
- [x] Make the safe live test default to the existing `jam` account and accept its password from `POSTOFFICE_CYRUS_PASSWORD` or `JAM_IMAP_PASSWORD`; optional username override remains available.
- [x] Run the integration test with Jam's PAM/IMAP password re-entered and exported in the same shell — 3 passed against the then-visible mailbox path.
- [ ] If changing Jam's password, use the authorized system account workflow and account for its effect on all local PAM services (not just IMAP). If the secret shown in the failed test traceback was real, rotate it; never record it here.

## Jam INBOX fixture messages

- [x] Add `scripts/add-jam-imap-fixtures.py`: prompts for Jam's password without echoing it, verifies TLS, checks stable fixture IDs, and APPENDs three synthetic messages directly to `INBOX` without an MTA.
- [x] Add `--check-only` to the fixture utility; it searches only and never APPENDs messages.
- [x] Validate the script's CLI and three-message builder offline.
- [x] Provide `scripts/add-jam-imap-fixtures.py`; the user reports running it from Jam's shell. This workspace cannot access Jam's credential or the Cyrus LMTP socket, so it has not independently verified delivery.
- [x] Run `python3 scripts/add-jam-imap-fixtures.py --check-only` on `minotaur`; confirmed fixture IDs `postoffice-jam-fixture-001`, `-002`, and `-003` are all present in Jam's INBOX. The command was read-only and prompted for the password without echoing it.

## Repeatable Cyrus onboarding checklist

Assume `sharedprefix: shared` and `/` hierarchy separators for the client
namespace. A Cyrus administrator uses the internal mailbox name in `cyradm`;
members see it under `shared/`.

### Personal mailbox for `<moniker>`

- [ ] Confirm `<moniker>` exists in the configured IMAP authentication backend and can authenticate over TLS.
- [ ] If Cyrus has not auto-created the personal mailbox, create `user/<moniker>` in `cyradm` (`user.<moniker>` if the server uses `unixhierarchysep: 0`).
- [ ] Verify the personal mailbox and owner ACL with `lam user/<moniker>`; do not make a personal mailbox shared by default.
- [ ] Test an IMAP login as `<moniker>` and confirm the personal INBOX is accessible.

### Shared mailbox `<mailbox>`

- [ ] Choose the exact client-visible name `shared/<mailbox>` and list the member principals that should have access.
- [ ] Check that no internal mailbox named `<mailbox>` already exists; then create the internal shared mailbox as `<mailbox>` with `cm <mailbox>` in the Cyrus admin namespace. Do **not** create `shared/<mailbox>` internally or the client path will be nested.
- [ ] Remove broad default access with `sam <mailbox> anyone none`.
- [ ] For each authorized member, grant only the needed rights. For Postoffice read/claim use `sam <mailbox> <moniker> lrswn`; for read-only access use `lrs` instead.
- [ ] Verify the final ACL with `lam <mailbox>` and verify each intended member can list/read it as `shared/<mailbox>`.
- [ ] If Cyrus advertises ANNOTATE, validate the annotation definitions and `n` permission on that exact server; otherwise Postoffice can use the `w` keyword fallback. Do not treat an ANNOTATE permission/configuration failure as a fallback case.
- [ ] Test the mailbox through Postoffice using a member-authenticated, certificate-verified IMAP connection.
