# Cyrus IMAP 3.12 configuration for Postoffice

These files target the Fedora/RHEL-style Cyrus package layout used by the
existing `cyrus-imapd` unit and certificate paths. They are source templates;
the Makefile installs them to Cyrus's standard paths. It does not initialize
the mailbox database or restart Cyrus.

Minotaur's active config is SQL auxprop and lives under
`zoidlan/minotaur/cyrus/`. This `etc-postoffice` template/Makefile is the legacy
generic saslauthd/PAM path; do not use it to configure Minotaur's SQL auth.

## Install destinations

| Source | Target |
| --- | --- |
| `imapd.conf` (rendered) | `/etc/imapd.conf` |
| `cyrus.conf` | `/etc/cyrus.conf` |
| `imapd.annotations` | `/etc/imapd.annotations` |
| `pam.d-imap` | `/etc/pam.d/imap` |
| `pam.d-bbsengine6` | `/etc/pam.d/bbsengine6` only if you choose to install that shared BBS PAM stack |
| `cyrus-imapd.service` | `/etc/systemd/system/cyrus-imapd.service` |

The local unit in `/etc/systemd/system` takes precedence over a package unit.
It starts Cyrus's master in the foreground (`master -D`) and explicitly uses
the standard Cyrus config paths. It runs the master as root so it can bind
ports 143/993; Cyrus drops worker privileges to `cyrus:mail` as set in
`imapd.conf`.

## Before installing

1. Confirm this is the intended Fedora/RHEL-style host and review its existing
   unit/config before replacing anything:

   ```bash
   systemctl cat cyrus-imapd
   rpm -q cyrus-imapd cyrus-sasl cyrus-sasl-plain
   ```

   The unit assumes `/usr/libexec/cyrus-imapd/master`. If the installed package
   places `master` elsewhere, change `ExecStart` in the local unit to that path.
2. The JSON configuration ships as package data at
   `postoffice/postoffice.json` (source: `src/postoffice/postoffice.json`). Set
   `postoffice.admin_moniker` there before building the wheel, or pass
   `POSTOFFICE_ADMIN_MONIKER` to the installer. The configured moniker is `jam`,
   as chosen for this server; keep its BBS/SASL account enabled, approved, and
   unexpired as it is promoted to production.
3. Ensure these TLS files already exist and match:
   - `/etc/pki/cyrus-imapd/cyrus-imapd.pem`
   - `/etc/pki/cyrus-imapd/cyrus-imapd-key.pem`

   Keep the private key out of Git. The Cyrus process must be able to read it;
   use root ownership and a Cyrus-readable group/mode, not world-readable
   permissions.
4. This legacy config retains the **saslauthd → PAM** authentication mode.
   Ensure `saslauthd` is installed/configured with PAM and its socket is
   `/run/saslauthd/mux`. Minotaur's SQL auxprop mode is configured separately
   in `zoidlan/minotaur/cyrus/`.
5. Back up existing `/etc/imapd.conf`, `/etc/cyrus.conf`,
   `/etc/imapd.annotations`, `/etc/pam.d/imap`, and the current unit before
   replacing them. Do not overwrite `/etc/pam.d/bbsengine6` without reviewing
   it; other services may use it.

## Install files

Use the host-owned SQL Cyrus Makefile from the workspace root. Its templates and
renderer are in `zoidlan/minotaur/cyrus/`; it backs up and rsyncs host config,
checks the SQL role/hash over the Unix socket, and daemon-reloads systemd. It
does not use this legacy low-level installer or restart Cyrus:

```bash
make -C zoidlan/minotaur deploy-cyrus POSTOFFICE_DATABASE=YOUR_DATABASE
```

The packaged admin moniker is `jam`. Set `POSTOFFICE_ADMIN_MONIKER` only when
intentionally overriding it. The Minotaur host Makefile installs its own SQL
config files; the low-level PAM installer in this directory is not used there.

`POSTOFFICE_CONFIG_FILE` or the Make variable `POSTOFFICE_CONFIG` can point to
an explicit alternate JSON for a one-off render; neither changes the packaged
default location. Runtime configuration also uses the package-data JSON by
default, with `POSTOFFICE_CONFIG_FILE` as an explicit override.

The legacy low-level `etc-postoffice/Makefile` can install `/etc/pam.d/imap`,
but it leaves an existing `/etc/pam.d/bbsengine6` in place. Do not use that PAM
path for Minotaur's SQL auxprop deployment.

## First initialization and start

On a **new Cyrus store only**, initialize Cyrus's databases once using the
`mkimap` executable supplied by the installed package. Locate it with
`rpm -ql cyrus-imapd | awk '$0 ~ /\/mkimap$/ {print}'`; do not rerun it against
an existing store. Make sure `/var/lib/imap` and `/var/spool/imap` are owned by
`cyrus:mail` before starting.

After confirming the TLS files, PostgreSQL Unix socket, `cyrus_sasl` role, Jam's
enabled SASL hash, and data directories, initialize a new store only if needed,
then enable and restart Cyrus explicitly:

```bash
sudo systemctl enable cyrus-imapd
make -C zoidlan/minotaur/cyrus restart
sudo systemctl status cyrus-imapd --no-pager
sudo journalctl -u cyrus-imapd -b --no-pager
```

The unit exposes IMAP/IMAPS (143/993) and a loopback-only LMTP listener on
`127.0.0.1:24`. It does not expose POP3, HTTP, or ManageSieve. A separate MTA
must be configured to deliver to LMTP; Cyrus by itself does not provide SMTP.

## Namespace and annotation cautions

`unixhierarchysep: yes` and `sharedprefix: shared` configure the desired
client-visible slash hierarchy. They do **not** rename existing mailboxes.
The live server previously listed `Shared Folders/shared/trouble`; moving to
`shared/trouble` requires a planned mailbox rename/namespace migration and
verification of ACLs. Do not assume a config copy performs that migration.

The annotation file contains only Postoffice's two current per-message claim
annotations, with Cyrus 3.12's six-field definition syntax. The `n` ACL right
is needed to write shared message annotations (along with read access).
Grant the required mailbox ACLs separately; the config does not grant mailbox
access by itself.

## References

- [Cyrus IMAP 3.12 `imapd.conf`](https://www.cyrusimap.org/3.12/imap/reference/manpages/configs/imapd.conf.html)
- [Cyrus IMAP 3.12 `cyrus.conf`](https://www.cyrusimap.org/3.12/imap/reference/manpages/configs/cyrus.conf.html)
- [Cyrus IMAP 3.12 `master`](https://www.cyrusimap.org/3.12/imap/reference/manpages/systemcommands/master.html)
- [Cyrus SASL SQL auxprop status](../handbook/todo/sql-auxprop-admin.md)
