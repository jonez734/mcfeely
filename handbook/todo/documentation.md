# Documentation follow-ups

## Documentation

- [x] `POSTOFFICE_AUTH_SETUP.md` is stale on the operator-venv layout
  [resolved 2026-09-04, `e271d84`].
  - Problem: `docs/POSTOFFICE_AUTH_SETUP.md` lines 75-98, 305-306 reference a
    shared foreign-owned venv and the old shared-venv install path. Since
    mistermcfeely now installs into `$VIRTUAL_ENV` (operator's active venv),
    those instructions are wrong.
  - Action: rewrite the "full install manually" section to drop the
    cross-project `cd ... && sudo make install-sysusers ...` and the
    multi-project deploytool invocation; replace with `deploytool
    postoffice.prod` (the new sudo-umbrella target). Same for the SELinux
    `restorecon` lines (they target the foreign venv, not the operator venv).
