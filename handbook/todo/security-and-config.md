# Security and configuration TODOs

## GPG signing and encryption

- [ ] Integrate with bbsengine6 GPG key system (see `bbsengine6/TODO.md`).
- [ ] Add GPG key configuration to Postoffice service:
  - [ ] Load member's GPG public key from `bbsengine6.member`.
  - [ ] Support encryption of fetched emails using recipient's GPG key.
- [ ] Add GPG signing for outbound mail/message content:
  - [ ] Sign outgoing messages with the member's GPG key.
  - [ ] Recipients can verify sender authenticity via GPG signature.
- [ ] Handle encrypted email processing:
  - [ ] Detect PGP encrypted emails during IMAP fetch.
  - [ ] Decrypt using member's private key (session-scoped passphrase).
  - [ ] Store decrypted content securely.
- [ ] Add message types:
  - [ ] `gpg_encrypt` — encrypt message for recipient.
  - [ ] `gpg_decrypt` — decrypt received encrypted message.
  - [ ] `gpg_sign` — sign message with user's GPG key.
  - [ ] `gpg_verify` — verify GPG signature on message.

## JSON config loader for database params

- [x] Ship `src/postoffice/postoffice.json` as Postoffice package data and use
  it as the runtime default. `POSTOFFICE_CONFIG_FILE` selects an explicit
  alternate JSON; Postoffice does not default to `/etc/postoffice`.
- [ ] Load database params from the packaged JSON and explicit overrides,
  mirroring the existing config-loader pattern in `src/postoffice/config.py`.
  When an entry is missing from the JSON,
  default it to the literal sentinel string `"NEEDINFO"` so missing values are
  obvious in logs and downstream code can detect them. Precedence:
  CLI flag > JSON config > `"NEEDINFO"`. Affected fields: `databasename`
  (already dropped from `__main__.py` defaults; the loader is the remaining
  work), and as candidates `databasehost`, `databaseport`, `databaseuser`,
  `databasepassword`, `databaseschema`, `bbsengineschema`. Spec target:
  `handbook/specs/config.md` (TBD).

## Split the owner role (object ownership)

Project: `mistermcfeely`. Package (the importable name used everywhere below):
`postoffice`. Follows the bed and casino split (see zoid6 `handbook/INSTALL.md`
section 4b).

- [ ] Create the `postoffice_obj` NOLOGIN owner role in the install step (same attributes as `bed_obj` and `casino_obj`).
- [ ] Ship `src/postoffice/sql/objects.json` (the package's `sql/` directory, so the path starts `postoffice/`) listing every table, view, sequence and function Postoffice creates.
- [ ] Make the install report `installed`, `partial` or `not installed` from that manifest.
- [ ] Remove any `ALTER ... OWNER TO zoid6` and the zoid6 owner-migration call from the install path.
- [ ] Add the owner entries to zoid6's `sql/owners.json` (`"package": "postoffice"`) and set `"enabled": true` for `postoffice` in `data/packages.json`.
- [ ] Verify the install order: `postoffice` after `casino`, before `zoid6 --install`. zoid6's gate loads each manifest from the installed `postoffice` package, so the manifest must be package data in `pyproject.toml`.
