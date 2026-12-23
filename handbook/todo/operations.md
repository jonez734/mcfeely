# Deployment and build operations

## Deploy targets and venv layout

- [x] Add the `tui` / `prod` split that `deploytool postoffice.{tui,prod}`
  resolves to. Operator-side `deploy-tui` (no sudo, installs into
  `$VIRTUAL_ENV`) and sudo-umbrella `deploy-prod` (sysusers + tmpfiles +
  systemd + etc + wheel install). The two sub-targets share the same
  `install-venv` step; both end in the operator's active venv
  (`$(OPERATOR_VENV)`).

  `deploytool/src/deploytool/lib.py:133` already declares
  `"mistermcfeely": ["tui", "prod"]` and the Makefile shape (build target +
  precheck-editable + verify-install + `WHEEL_PACKAGES := bbsengine6
  mistermcfeely`) is pinned by `tests/test_deploy_shadow_install.py` in the
  deploytool submodule.

- [x] Operator-venv layout (no shared `/var/lib/<other>/venv` ownership)
  [2026-09-04, `14154e2`]. The shared-foreign-venv layout was dropped in favor
  of the operator's active venv so mistermcfeely has no cross-project install
  coupling. The `VENV_DIR`/`VENV_OWNER`/`VENV_GROUP`/`VENV_SHARED` block at
  `mistermcfeely/Makefile:73-76` (old) was removed.

## Build infrastructure

- [x] PREPARE_BUILD protection for in-tree `build/` (@since 20260820).
  - Problem: `mistermcfeely/Makefile` `install-venv` target ran `python -m build` twice — against `$(BBSENGINE_DIR)` and `$(CURDIR)`. There was no `PREPARE_BUILD` macro before either of them, so a foreign-owned `build/` in any of those trees EPERM'd on setuptools' `chown` when populating `dist-info/`.
  - Solution: `PREPARE_BUILD` macro added to `mistermcfeely/Makefile` mirroring `bed/Makefile:163-185` and called on each of the two dirs before the corresponding `python -m build` line.
