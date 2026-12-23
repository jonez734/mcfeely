# BBS account onboarding

## Example: onboard `alice` as a regular BBS user (pending)

Complete this when adding Alice. The operator performing member creation must
already have BBS member-management privileges; Alice herself must receive no
sysop or Cyrus administrator privileges.

- [ ] In the BBS Engine console, open **Members → New Member** and create moniker `alice`; set her login ID, email, and BBS login password, then confirm the add.
- [ ] In the member Flags step, explicitly leave `SYSOP` false; do not assign the `sysop` role. Verify the BBS `issysop` check returns false for `alice`.
- [ ] Verify `alice` is not listed in Cyrus `admins:` and has no `a` (administer) ACL right on any shared mailbox.
- [ ] Before onboarding, provide/use a secure prompt-based way to set an inbound IMAP password for an existing BBS member. The API is `member_password.set_personal_password(..., password_type="inbound", set_sasl=True)`; it updates the encrypted personal password and synchronizes the SASL hash. There is currently no dedicated CLI for this existing-member case. Do not use Postoffice's Cyrus **Create account** screen after BBS member creation (it inserts a new member row). Never put the secret in this TODO, a command argument, or shell history.
- [ ] Create Alice's personal Cyrus mailbox as `user/alice` only if Cyrus has not auto-created it; verify its owner ACL. Do not create a shared Alice mailbox.
- [ ] If Alice should read and claim `shared/trouble`, grant only `lrswn` with `sam trouble alice lrswn` in the Cyrus admin namespace; otherwise do not grant her access. Verify with `lam trouble`.
- [ ] Test a certificate-verified IMAP login as `alice`, then use Postoffice to confirm she can see only her personal mailbox and explicitly granted shared mailboxes.
- [ ] Confirm Alice cannot access sysop-only Postoffice or BBS administration features.
