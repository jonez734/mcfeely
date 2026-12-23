# Cyrus/Postoffice installation configuration

## Cyrus admin moniker

The Postoffice configuration key `postoffice.admin_moniker` selects the
principal written to Cyrus's `admins:` setting by `render_imapd_conf.py`.
It grants Cyrus server-administrator privileges; it does **not** make the
member a BBS sysop or grant Postoffice TUI administration privileges.

Set it in `/etc/postoffice/postoffice.json`:

```json
{
  "postoffice": {
    "admin_moniker": "your-designated-sysop"
  }
}
```

For an isolated test server, the value may be `jam`:

```json
{
  "postoffice": {
    "admin_moniker": "jam"
  }
}
```

`POSTOFFICE_ADMIN_MONIKER` overrides the JSON value for one install/render
operation. The renderer rejects empty values, whitespace, and Cyrus config
comment delimiters to prevent generating multiple or injected admin entries.
The configured moniker must exist in the active Cyrus authentication backend;
with SQL auxprop it also needs an enabled, approved, unexpired BBS member row and
SASL password hash.

The `etc-postoffice/Makefile` install target renders `imapd.conf` to both
`/etc/imapd.conf` and `/etc/postoffice/imapd.conf`. Cyrus does not read
`postoffice.json` directly. After rendering, restart Cyrus and verify that the
configured admin can authenticate before disabling any previous break-glass
path. Do not use `jam` as a production Cyrus admin unless that is explicitly
intended.

The Cyrus `admins:` value is separate from the BBS member's `SYSOP` flag/role.
Keep the Postoffice TUI's BBS sysop checks enabled independently.

## SQL auxprop note

The SQL auxprop configuration is an alternative Cyrus authentication mode, not
enabled merely by setting `admin_moniker`. The tracked
`etc-postoffice/sasl2-sql.conf` is an inactive example and is not installed by
`make install`. The active Cyrus SASL settings must select the SQL auxprop
plugin, and the SQL plugin needs a least-privilege DB role and a securely
provisioned database credential.

Upstream Cyrus SASL documents `sql_passwd` as the password value itself; the SQL
plugin does not interpret it as a file path or expand an environment variable.
The SASL application determines which configuration source is read, so do not
assume a generic `/etc/sasl2/sql.conf` is loaded by Cyrus IMAP. Verify the
installed plugin, service-specific configuration path, and secret-delivery
method on the target host before enabling SQL auxprop. The installer deliberately
does not install the inactive example, and `make uninstall` leaves operator SASL
configuration and credentials untouched.

References:

- [Cyrus SASL SQL options](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/options.rst)
- [Cyrus SASL system-administrator guide](https://github.com/cyrusimap/cyrus-sasl/blob/master/docsrc/sasl/sysadmin.rst)
- [Cyrus SASL SQL plugin source](https://github.com/cyrusimap/cyrus-sasl/blob/master/plugins/sql.c)
