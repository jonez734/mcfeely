PROJECT = mistermcfeely
MEDIA = /run/media/jam/BEA6-BBCE/work/$(PROJECT)/

# Distribution name (must match [project].name in pyproject.toml).
# Used for wheel filenames (PEP 427 default) and pip install key.
DIST_NAME = postoffice

VERSION = $(shell date +%Y%m%d%H%M)

PYTHON ?= python3.12
PIP ?= $(PYTHON) -m pip

# Local wheel output directory. Defaults to `dist/` (relative to the
# project root) so wheels land in the project's own tree and the
# operator doesn't need to be in the `repo` group to write them.
# Override with OUTDIR= on the make command line or in the shell env
# to write elsewhere (e.g. the cross-project /srv/repo/postoffice/
# location used by bed/casino/zoid6/bbsengine6).
OUTDIR ?= dist/
WHEEL_PACKAGES := $(DIST_NAME)

# Postoffice-only runtime dependencies. bbsengine6 and bed are supplied by zoid6's shared venv.
# Keep these versions aligned with [project].dependencies in pyproject.toml.
POSTOFFICE_RUNTIME_DEPS := "cryptography>=41.0.0" "passlib>=1.7.4"

DEPLOY_EDITABLE ?=
DEPLOY_WITH_DEPS ?=
DEPLOY_UPGRADE ?=
PIP_UPGRADE_FLAG := $(if $(filter 1,$(DEPLOY_UPGRADE)),--upgrade,)

OPERATOR_VENV ?= $(or $(VIRTUAL_ENV),$(sys.prefix))
OPERATOR_PYTHON ?= $(if $(VIRTUAL_ENV),$(VIRTUAL_ENV)/bin/python,$(PYTHON))
VENV_DIR ?= $(or $(DEPLOY_PREFIX),$(HOME)/.venv)
VENV_PYTHON ?= python3.12

WHEEL_DIR = /tmp/$(PROJECT)-$$

.PHONY: all help clean deep-clean backup version build
.PHONY: install uninstall
.PHONY: install-venv uninstall-venv venv
.PHONY: stage deploy-tui deploy-prod

all: help

# Sudo/FHS targets (sysusers, tmpfiles, systemd, etc, restorecon) live in
# ops.mk. Included after `all: help` so the default goal stays `all`.
include ops.mk

help:
	@echo "$(PROJECT) - Post Office email management for BBS"
	@echo ""
	@echo "Targets:"
	@echo "  install            Full install: sysusers + tmpfiles + venv + systemd + etc"
	@echo "  uninstall          Full uninstall"
	@echo "  stage              Operator-side (no sudo): build + install into \$$VIRTUAL_ENV (canonical)"
	@echo "  deploy-tui         Operator-side (no sudo): install into \$$VIRTUAL_ENV (active venv)"
	@echo "  deploy-prod        Sudo umbrella: sysusers + tmpfiles + systemd + etc + wheel install"
	@echo "  build              Build the $(DIST_NAME) wheel into \$$(OUTDIR) (default: dist/)"
	@echo "  version            Stamp src/postoffice/_version.py with date + git hash"
	@echo "  clean              Remove build artifacts (operator-owned only; safe, non-interactive)"
	@echo "  deep-clean         Like clean, plus renames foreign-owned build/ to build.to_remove.<pid>"
	@echo "                     (operator can't rm-rf foreign-owned trees; needs privileged cleanup)"
	@echo "  backup             Rsync project to $(MEDIA)"
	@echo ""
	@echo "  install-sysusers   Create postoffice user and group via systemd-sysusers"
	@echo "  uninstall-sysusers Remove sysusers.d/postoffice.conf"
	@echo "  install-tmpfiles   Create /var/lib/postoffice via systemd-tmpfiles"
	@echo "  uninstall-tmpfiles Remove tmpfiles.d/postoffice.conf"
	@echo "  install-venv       Install Postoffice runtime dependencies and wheel into \$$VIRTUAL_ENV"
	@echo "  venv               Install Postoffice and its runtime dependencies into DEPLOY_PREFIX"
	@echo "  uninstall-venv     Remove only $(DIST_NAME) from the selected venv"
	@echo "  restorecon         Relabel venv binaries for SELinux (Fedora/RHEL)"
	@echo "  install-systemd    (no postoffice service units remain)"
	@echo "  uninstall-etc      Remove installed config files"
	@echo ""
	@echo "Environment variables:"
	@echo "  OUTDIR=/path/to/   Wheel output directory (default: dist/, i.e. local project tree)."
	@echo "                     Override to write to the cross-project /srv/repo/postoffice/"
	@echo "                     location when /srv/repo/ is writable (e.g. operator in repo group)."
	@echo "  DEPLOY_EDITABLE=1  deploy-tui installs editable from src/ (set by 'deploytool --editable')"
	@echo "  DEPLOY_WITH_DEPS=1 precheck-editable warns instead of hard-failing (set by 'deploytool --with-deps')"
	@echo "  DEPLOY_UPGRADE=1   pass --upgrade to pip install (default; set by 'deploytool --upgrade')"
	@echo "  VIRTUAL_ENV        target venv for pip install (auto-detected from active shell)"

version:
	@echo '__version__ = "0.0.1.dev$(VERSION)"' > src/postoffice/_version.py
	@echo '__datestamp__ = "$(VERSION)"' >> src/postoffice/_version.py
	@echo '__githash__ = "'`git log -1 --format='%H' 2>/dev/null | cut -c 1-16`'"' >> src/postoffice/_version.py
	@cat src/postoffice/_version.py

# Make sure $(1)/build/ exists with mode 1775 (sticky + rwxrwxr-x) before
# invoking `python -m build`. Mirrors bed/Makefile PREPARE_BUILD; see
# TODO.md for the cross-project standardization rationale.
#
# When the existing `build/` is foreign-owned, rename it to a unique
# `build.stale.XXXXXX` suffix (each invocation gets its own suffix via
# `mktemp -u`) so the `mv` is a rename (atomic, only needs write on
# the parent — works through a foreign-owned sticky bit) rather than
# a move-into (which fails on the second run because the first run
# created the destination dir).
PREPARE_BUILD = \
	if [ -d $(1)/build ] && [ ! -O $(1)/build ]; then \
		STALE_SUFFIX=$$(mktemp -u -p $(1) build.stale.XXXXXX) && \
			mv $(1)/build "$$STALE_SUFFIX" 2>/dev/null || true; \
	fi; \
	mkdir -p $(1)/build && chmod g-s,+t $(1)/build

# Build only the Postoffice distribution wheel into $(OUTDIR). The
# bbsengine6 runtime dependency is owned and installed by the zoid6 venv;
# this project must not build or replace a bbsengine6 wheel.
build: clean version
	$(call PREPARE_BUILD,$(CURDIR))
	@mkdir -p $(OUTDIR)
	$(PYTHON) -m build --no-isolation --wheel --outdir $(OUTDIR) $(CURDIR)
	@echo "$(DIST_NAME) wheel built into $(OUTDIR)"

# Hard-fail precondition for `deploy-tui` (non-editable branch).
#
# PEP 660 / setuptools' `__editable___<pkg>_*_finder` `.pth` hook
# makes an editable install of `<pkg>` in a venv mutually exclusive
# with a wheel install of the same `<pkg>` into the same venv.
# Mirrors bbsengine6/py/src/Makefile precheck-editable; iterates
# over the Postoffice-owned package list in $(WHEEL_PACKAGES).
#
# The macro runs from operator context (no sudo). It reads
# dist-info/direct_url.json directly per PEP 610 (no `pip show`,
# which would need sudo to query a foreign-owned venv). When the
# target is the operator's active venv, this stays no-sudo end-to-end.
#
# Behavior branches on DEPLOY_WITH_DEPS:
#   - unset (default): hard-fail with the two clean remedies.
#   - 1: warn-and-proceed; verify-install becomes the correctness check.
define precheck-editable
	@for pkg in $(WHEEL_PACKAGES); do \
		DISTINFO_DIR=$$($(OPERATOR_PYTHON) -c "import sysconfig,glob,os; \
purelib=sysconfig.get_paths()['purelib']; \
candidates=glob.glob(os.path.join(purelib, '$$pkg-*.dist-info')); \
print(candidates[0] if candidates else '')" 2>/dev/null); \
		if [ -z "$$DISTINFO_DIR" ]; then continue; fi; \
		DIRECT_URL="$$DISTINFO_DIR/direct_url.json"; \
		if [ -f "$$DIRECT_URL" ] && grep -q '"editable": true' "$$DIRECT_URL"; then \
			EDITABLE_SRC=$$($(OPERATOR_PYTHON) -c "import json; \
print(json.load(open('$$DIRECT_URL')).get('url',''))" 2>/dev/null); \
			if [ "$(DEPLOY_WITH_DEPS)" = "1" ]; then \
				echo "deploy-tui: WARNING: $$pkg is installed editable in the operator venv" >&2; \
				echo "  editable source: $$EDITABLE_SRC" >&2; \
				echo >&2; \
				echo "DEPLOY_WITH_DEPS=1 is set (deploy --with-deps), so precheck-editable is" >&2; \
				echo "proceeding with the wheel install. If the editable .pth finder shadows it" >&2; \
				echo "(the common case), verify-install will abort with a precise diagnosis." >&2; \
			else \
				echo "deploy-tui: $$pkg is installed editable in the operator venv" >&2; \
				echo "  editable source: $$EDITABLE_SRC" >&2; \
				echo >&2; \
				echo "Editable and wheel installs of the same distribution name can't coexist in" >&2; \
				echo "one venv (the editable .pth finder shadows subsequent wheel installs), so" >&2; \
				echo "this Makefile refuses to silently no-op. Pick one:" >&2; \
				echo >&2; \
			echo "  1) Stay in editable mode: deploy --editable $(DIST_NAME).tui" >&2; \
			echo "  2) Switch to wheel mode: pip uninstall $$pkg && deploy $(DIST_NAME).tui" >&2; \
			echo "  3) Override for this run only: deploy --with-deps $(DIST_NAME).tui" >&2; \
			echo >&2; \
			echo "(The Makefile intentionally doesn't 'fix' this for you — see" >&2; \
			echo " precheck-editable in $(PROJECT)/Makefile.)" >&2; \
				exit 1; \
			fi; \
		fi; \
	done
endef

# Post-install triple-check (filename / METADATA / dist-info Version).
# Catches silent no-ops where `pip install <wheel>` exits 0 without
# replacing the prior install. Runs from operator context (no sudo),
# reading dist-info/METADATA directly per PEP 376. Editable installs
# (DEPLOY_EDITABLE=1) skip this — pip show for an editable install
# reports the source-tree version, not a wheel version.
#
# Takes the wheel directory as $(1) (default: $(OUTDIR)). Iterates
# over $(WHEEL_PACKAGES) so verification matches the owned package list.
define verify-install
	@for pkg in $(WHEEL_PACKAGES); do \
		WHEEL=$$(ls -t $(1)/$$pkg-*.whl 2>/dev/null | head -1); \
		if [ -z "$$WHEEL" ]; then \
			echo "verify-install: no wheel matching $$pkg-*.whl in $(1)" >&2; \
			exit 1; \
		fi; \
		WHEEL_NAME=$${WHEEL##*/}; \
		EXPECTED_FROM_FILENAME=$${WHEEL_NAME#$$pkg-}; \
		EXPECTED_FROM_FILENAME=$${EXPECTED_FROM_FILENAME%-py3-none-any.whl}; \
		EXPECTED_FROM_METADATA=$$(unzip -p "$$WHEEL" '*/METADATA' 2>/dev/null | awk -F': ' '/^Version: / {print $$2; exit}'); \
		echo "=== verify-install ($$pkg) ==="; \
		echo "  wheel filename Version: $$EXPECTED_FROM_FILENAME"; \
		echo "  wheel METADATA Version: $$EXPECTED_FROM_METADATA"; \
		DISTINFO_META=$$($(OPERATOR_PYTHON) -c "import sysconfig,glob,os; \
purelib=sysconfig.get_paths()['purelib']; \
candidates=glob.glob(os.path.join(purelib, '$$pkg-*.dist-info', 'METADATA')); \
print(candidates[0] if candidates else '')" 2>/dev/null); \
		if [ -z "$$DISTINFO_META" ] || [ ! -r "$$DISTINFO_META" ]; then \
			echo "verify-install FAILED: $$pkg dist-info/METADATA not readable at $$DISTINFO_META" >&2; \
			exit 1; \
		fi; \
		INSTALLED=$$(awk -F': ' '/^Version: / {print $$2; exit}' "$$DISTINFO_META"); \
		echo "  dist-info Version:    $$INSTALLED"; \
		if [ "$$INSTALLED" != "$$EXPECTED_FROM_FILENAME" ] \
			|| [ "$$INSTALLED" != "$$EXPECTED_FROM_METADATA" ]; then \
			echo "verify-install FAILED: $$WHEEL was installed but dist-info METADATA does not agree" >&2; \
			echo "  expected filename:  $$EXPECTED_FROM_FILENAME" >&2; \
			echo "  expected METADATA:  $$EXPECTED_FROM_METADATA" >&2; \
			echo "  dist-info Version:  $$INSTALLED" >&2; \
			exit 1; \
		fi; \
		echo "verify-install OK: dist-info reports $$INSTALLED"; \
	done
endef

# Operator-side local build + install (no sudo). Builds wheels into
# $(OUTDIR), then installs editable or the freshly-built wheel into the
# operator's active venv. `stage` is the canonical name; deploy-tui is kept
# as an alias so deploytool's tui mapping keeps working.
stage: deploy-tui

# Operator-side install path (no sudo). Builds wheels into $(OUTDIR),
# then either installs editable from source or installs the freshly-
# built wheel into the operator's active venv. Mirrors casino.tui /
# bbsengine6.tui.
deploy-tui: build
ifeq ($(DEPLOY_EDITABLE),1)
	$(PIP) install $(PIP_UPGRADE_FLAG) --no-cache-dir -e .
	-rm -rf *.egg-info
else
	@$(precheck-editable)
	@WHEEL=$$(ls -t $(OUTDIR)/$(DIST_NAME)-*.whl 2>/dev/null | head -1); \
	if [ -z "$$WHEEL" ]; then \
		echo "no wheel found in $(OUTDIR); run \`make build\` first" >&2; \
		exit 1; \
	fi; \
	echo "installing $$WHEEL into $$(realpath $(VIRTUAL_ENV) 2>/dev/null || echo $$VIRTUAL_ENV)"; \
	$(PIP) install $(PIP_UPGRADE_FLAG) --no-cache-dir "$$WHEEL"
	@$(call verify-install,$(OUTDIR))
endif
	@echo "$(PROJECT) installed into operator venv"

# Sudo umbrella — everything that needs sudo (sysusers, tmpfiles,
# systemd, /etc config) plus the wheel install into the operator's
# active venv. Forward DEPLOY_EDITABLE / DEPLOY_WITH_DEPS /
# DEPLOY_UPGRADE so the operator's CLI choices propagate.
deploy-prod:
	$(MAKE) install DEPLOY_EDITABLE=$(DEPLOY_EDITABLE) DEPLOY_WITH_DEPS=$(DEPLOY_WITH_DEPS) DEPLOY_UPGRADE=$(DEPLOY_UPGRADE)
	@echo "$(PROJECT) installed (production)"

install-venv:
	@mkdir -p $(WHEEL_DIR)
	@rm -f $(WHEEL_DIR)/*.whl
	$(MAKE) version
	$(call PREPARE_BUILD,$(CURDIR))
	$(PYTHON) -m build --no-isolation --wheel --outdir $(WHEEL_DIR) $(CURDIR)
	@$(precheck-editable)
	$(PIP) install --no-cache-dir $(POSTOFFICE_RUNTIME_DEPS)
	$(PIP) install $(PIP_UPGRADE_FLAG) --no-deps $(WHEEL_DIR)/$(DIST_NAME)-*.whl
	@$(call verify-install,$(WHEEL_DIR))
	$(OPERATOR_PYTHON) -m pip check
	rm -rf $(WHEEL_DIR)
	@echo "Installed $(DIST_NAME) and its direct runtime dependencies into $(OPERATOR_VENV)"

uninstall-venv:
	@echo "$(DIST_NAME) installs into the selected venv (\$$VIRTUAL_ENV / DEPLOY_PREFIX)."
	@echo "Remove via: $(PIP) uninstall $(DIST_NAME)"
	@echo "(This Makefile does not maintain a per-project venv directory.)"

# Deploytool's `postoffice.venv` installs this distribution into zoid6's
# shared runtime venv. bbsengine6 and the other runtime dependencies are
# managed by zoid6, not built or upgraded by this target.
venv:
	@if [ ! -x "$(VENV_DIR)/bin/python" ]; then \
		command -v "$(VENV_PYTHON)" >/dev/null 2>&1 || { echo "venv: $(VENV_PYTHON) not found; install it or set VENV_PYTHON" >&2; exit 1; }; \
		"$(VENV_PYTHON)" -m venv "$(VENV_DIR)" || { echo "venv: could not create $(VENV_DIR)" >&2; exit 1; }; \
	fi
	"$(VENV_DIR)/bin/python" -m pip install --upgrade pip build
	$(MAKE) install-venv PYTHON="$(VENV_DIR)/bin/python" VIRTUAL_ENV="$(VENV_DIR)" OPERATOR_VENV="$(VENV_DIR)" OPERATOR_PYTHON="$(VENV_DIR)/bin/python" PIP="$(VENV_DIR)/bin/python -m pip"

install: build install-sysusers install-tmpfiles install-venv install-systemd install-etc
	@echo "$(PROJECT) fully installed. Run: systemctl restart cyrus-imapd"

uninstall: uninstall-systemd uninstall-venv uninstall-tmpfiles uninstall-sysusers uninstall-etc
	@echo "$(PROJECT) fully uninstalled"

clean:
	-rm -rf build dist
	-rm -rf *.egg-info
	-find . -type d -name __pycache__ -exec rm -rf {} +
	-find . -type d -name .pytest_cache -exec rm -rf {} +
	-find . -type d -name .ruff_cache -exec rm -rf {} +
	-find . -type d -name .mypy_cache -exec rm -rf {} +
	-rm -rf build.stale.* build.old.*
	-rm -rf *.egg-info.old.* *.egg-info.stale.*
	$(MAKE) -C src clean
	$(MAKE) -C sql clean

# deep-clean: the same as `clean` PLUS tries to remove foreign-owned
# build/ directories (those created by another user / under a
# different login) that `clean` can't rm-rf because the files inside
# are not owned by the operator. Each `build/` is renamed to
# `build.to_remove.<pid>` first (cheap; rename only needs write on
# the parent dir), and the actual rm-rf of the renamed tree is left
# to a cron / cleanup script that runs as a privileged user. This
# keeps the operator's `make` flow non-interactive while still
# surfacing the foreign-owned dirs in a predictable place.
deep-clean: clean
	@for d in build build.stale.* build.old.*; do \
		if [ -e "$$d" ] && [ ! -O "$$d" ]; then \
			TARGET="$${d}.to_remove.$$$$"; \
			echo "deep-clean: foreign-owned $$d, renaming to $$TARGET (operator can't rm-rf; needs privileged cleanup)"; \
			mv "$$d" "$$TARGET" 2>/dev/null || true; \
		fi; \
	done

backup:
	rsync --recursive --verbose --exclude=.venv . $(MEDIA)
