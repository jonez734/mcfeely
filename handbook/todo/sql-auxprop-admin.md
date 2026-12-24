# SQL auxprop and Cyrus admin identity

## Admin moniker key

- [x] Add `postoffice.admin_moniker` configuration with `POSTOFFICE_ADMIN_MONIKER` override.
- [x] Validate the moniker as one safe Cyrus config token; reject empty values, whitespace, and comment delimiters.
- [x] Render exactly one Cyrus `admins:` directive from the configured moniker during `etc-postoffice/Makefile install`.
- [x] Configure package-data `postoffice.admin_moniker` as `jam` per operator decision; this value is not a secret.
- [x] Test config lookup, environment override, invalid input, renderer output, and installer Makefile syntax.
- [ ] Render Cyrus config from the packaged Jam admin moniker and verify Jam can authenticate as Cyrus admin with its SASL password.

## SQL auxprop rollout (not active yet)

- [x] Verify upstream Cyrus SASL documentation/source: `sql_passwd` is a literal password option, not a file reference or environment-variable expansion. The application determines its SASL configuration source; the generic `/etc/sasl2/sql.conf` path is not proven for Cyrus IMAP.
- [x] Keep the generic `/etc/sasl2/sql.conf` example inactive; Minotaur's SQL options live in `zoidlan/minotaur/cyrus/imapd.conf` with Cyrus `sasl_` prefixes.
- [x] Add Minotaur PostgreSQL loopback-TCP/Unix-socket config and peer mapping. `postoffice --install` creates the configured passwordless peer role through `bbsengine6.database.createrol()` and applies least-privilege grants from packaged SQL; Cyrus's role is rejected over TCP.
- [x] Add Minotaur SQL-auxprop Cyrus config and a host Makefile that backs up and rsyncs it, daemon-reloads systemd, and leaves restart explicit.
- [x] Make SASL-only password set/reset use a hidden prompt when no password is supplied; argv passwords require an explicit unsafe opt-in.
- [ ] On `minotaur`, confirm the active PostgreSQL socket directory, PGDATA TLS certificate/key, installed `libsql.so`, and Cyrus worker account.
- [ ] Confirm the actual Postoffice database name; deploy bbsengine6 with `engine.member_is_approved(text)`, apply migration `sql/008_add_member_accountexpires.sql` to existing DBs, run stage-one startup, then run `postoffice --install` as a PostgreSQL superuser to create the role/schema and apply its grants.
- [ ] Set Jam's independent SASL password through the hidden prompt; verify the row is enabled and Jam is approved/unexpired. Set a non-sysop test member the same way.
- [ ] Install Postgres config with `deploy minotaur.postgresql18`, deploy/start bbsengine6, apply migration 008 if needed, run `postoffice --install`, then install Cyrus config with `deploy minotaur.cyrus POSTOFFICE_DATABASE=<db>`; restart PostgreSQL/Cyrus only in the reviewed order.
- [ ] Verify Cyrus SQL auxprop accepts `$6$` hashes, Jam retains `cyradm` admin access, and wrong/disabled/unapproved/expired accounts fail without PAM fallback.
- [ ] Grant each approved member the required ACL on the shared `trouble` mailbox; auth credentials remain per-user, not per-mailbox.
- [ ] Keep Postfix PGSQL routing maps separate from Cyrus SQL authentication; decide whether dynamic address routing is needed before enabling them.

Upstream references used for the configuration review:

- [Cyrus SASL SQL options](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/options.rst)
- [Cyrus SASL system-administrator guide](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/sysadmin.rst)
- [Cyrus SASL SQL plugin source](https://github.com/cyrusimap/cyrus-sasl/blob/master/plugins/sql.c)
