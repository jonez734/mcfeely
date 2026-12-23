# SQL auxprop and Cyrus admin identity

## Admin moniker key

- [x] Add `postoffice.admin_moniker` configuration with `POSTOFFICE_ADMIN_MONIKER` override.
- [x] Validate the moniker as one safe Cyrus config token; reject empty values, whitespace, and comment delimiters.
- [x] Render exactly one Cyrus `admins:` directive from the configured moniker during `etc-postoffice/Makefile install`.
- [x] Add a test-only config case that renders `admins: jam`; do not set `jam` as a production default.
- [x] Test config lookup, environment override, invalid input, renderer output, and installer Makefile syntax.
- [ ] On the isolated test server, set `postoffice.admin_moniker` to `jam`, render the Cyrus config, and verify Jam can authenticate as Cyrus admin before using a production admin identity.

## SQL auxprop rollout (not active yet)

- [x] Verify upstream Cyrus SASL documentation/source: `sql_passwd` is a literal password option, not a file reference or environment-variable expansion. The application determines its SASL configuration source; the generic `/etc/sasl2/sql.conf` path is not proven for Cyrus IMAP.
- [x] Keep the SQL example inactive: `make install` no longer installs its unverified config or dummy secret file, and `make uninstall` does not remove operator-managed SASL credentials.
- [ ] On `minotaur`, confirm the installed Cyrus SASL SQL plugin package/module, version, effective Cyrus IMAP SASL configuration source, and plugin-specific option lookup before selecting an install path.
- [ ] Design and test secure runtime provisioning for the literal `sql_passwd` option using a mechanism supported by the installed service. Do not commit the database password, put it in argv, or assume a path/environment expansion works.
- [ ] Set the target production database and create a dedicated read-only role with access only to `postoffice.sasl_password` and BBS approval/expiry fields.
- [ ] Provision separate inbound IMAP passwords for members and sync hashes with `member_password.set_personal_password(..., password_type="inbound", set_sasl=True)`.
- [ ] Ensure `postoffice_admin_moniker` has an approved, unexpired member row and enabled SASL hash before switching Cyrus to SQL auxprop.
- [ ] Switch Cyrus from its current SASL/PAM mode to SQL auxprop in a controlled maintenance window; do not retain a local-password fallback for regular users if independent IMAP passwords are required.
- [ ] Verify Jam and a non-sysop member authenticate with distinct IMAP passwords, and verify the configured Cyrus admin retains cyradm access.
- [ ] Grant each approved member the required ACL on the shared `trouble` mailbox; auth credentials remain per-user, not per-mailbox.
- [ ] Keep Postfix PGSQL routing maps separate from Cyrus SQL authentication; decide whether dynamic address routing is needed before enabling them.

Upstream references used for the configuration review:

- [Cyrus SASL SQL options](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/options.rst)
- [Cyrus SASL system-administrator guide](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/sysadmin.rst)
- [Cyrus SASL SQL plugin source](https://github.com/cyrusimap/cyrus-sasl/blob/master/plugins/sql.c)
