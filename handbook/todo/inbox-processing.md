# Personal INBOX processing

## Requested workflow

- [x] List Jam's existing personal `INBOX` through the member-authenticated TUI.
- [x] Read messages and claim/unclaim by UID through the typed domain seam.
- [x] Reply to a message using `Reply-To` when present, otherwise `From`; preserve `Message-ID` threading headers and send through a configured, certificate-verified SMTP relay.
- [x] Delete a selected message by UID. Use `UID EXPUNGE <uid>` only when Cyrus advertises UIDPLUS; otherwise mark only that UID `\Deleted` and never issue mailbox-wide EXPUNGE.
- [x] Add Reply/Delete actions to the message detail TUI with safe confirmation and clear transport/ACL errors.
- [x] Hide messages marked `\Deleted` from subsequent list views.
- [x] Add unit tests for UID deletion, reply headers, SMTP TLS/auth, and TUI actions; tests use mocked SMTP and never send email.
- [ ] Configure and run a test SMTP relay for a live reply test. Postfix is currently inactive on this host; IMAP/Cyrus tests do not require it.

Fixture messages can be added to Jam's INBOX with `scripts/add-jam-imap-fixtures.py`; the script uses IMAP APPEND over verified TLS and does not use an MTA. The user reports running it; fixture visibility still needs confirmation from the Postoffice TUI.
