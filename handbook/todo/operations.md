# Deployment and build operations

## Deploy targets and venv layout

- [x] Register `postoffice.{venv,tui}` in Deploytool; `mistermcfeely`
  remains an alias for the physical checkout. `postoffice.venv` installs the
  Postoffice wheel and its app-specific dependencies into `DEPLOY_PREFIX`
  (default `/home/zoid6/venv`). The zoid6 venv owns BBS Engine, Bed, and shared
  runtime dependencies; Postoffice does not build or replace a BBS Engine wheel.

- [x] The Postoffice Makefile's `venv` target honors `DEPLOY_PREFIX`, creates
  the target venv if needed, installs `cryptography` and `passlib`, installs the
  `postoffice` wheel with `--no-deps`, then runs `pip check`. `bbsengine6` stays
  owned by the zoid6 venv deployment.
  Its wheel manifest and editable/install verification loops contain only the
  Postoffice distribution.

- [x] Explicit `--prefix` overrides the registered `/home/zoid6/venv` default.
  Under `deploy --with-deps postoffice.venv`, Deploytool delegates environment
  preparation to `zoid6.venv` before installing Postoffice.

## Build infrastructure

- [x] PREPARE_BUILD protects the Postoffice in-tree `build/` before wheel
  creation. The Postoffice build no longer enters or mutates the sibling
  `bbsengine6` source/build tree.
