# Deployment and build operations

## Deploy targets and venv layout

- [x] Register `postoffice.{venv,tui}` in Deploytool; `mistermcfeely`
  remains an alias for the physical checkout. `postoffice.venv` installs only
  the Postoffice wheel into `DEPLOY_PREFIX` (default `/home/zoid6/venv`). The
  zoid6 venv owns BBS Engine and other shared runtime dependencies; Postoffice
  does not build, replace, or install a BBS Engine wheel.

- [x] The Postoffice Makefile's `venv` target honors `DEPLOY_PREFIX`, creates
  the target venv if needed, installs only `postoffice` with `--no-deps`, then
  runs `pip check` to verify the zoid6-owned dependencies are already present.
  Its wheel manifest and editable/install verification loops contain only the
  Postoffice distribution.

- [x] Explicit `--prefix` overrides the registered `/home/zoid6/venv` default.
  Under `deploy --with-deps postoffice.venv`, Deploytool delegates environment
  preparation to `zoid6.venv` before installing Postoffice.

## Build infrastructure

- [x] PREPARE_BUILD protects the Postoffice in-tree `build/` before wheel
  creation. The Postoffice build no longer enters or mutates the sibling
  `bbsengine6` source/build tree.
