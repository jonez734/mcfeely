# Install Cyrus 3.12 configuration into the standard system locations.
# Run as root on the target host: make install [POSTOFFICE_ADMIN_MONIKER=...]

DESTDIR ?=
ETCDIR := $(DESTDIR)/etc
PAM_ETCDIR := $(ETCDIR)/pam.d
SYSTEMD_DIR := $(ETCDIR)/systemd/system
POSTOFFICE_CONFIG ?= $(CURDIR)/../src/postoffice/postoffice.json

ifneq ($(strip $(POSTOFFICE_ADMIN_MONIKER)),)
export POSTOFFICE_ADMIN_MONIKER
endif

CONFIG_FILES := cyrus.conf imapd.conf imapd.annotations render_imapd_conf.py
PAM_FILES := pam.d-imap
SHARED_PAM_TEMPLATE := pam.d-bbsengine6
SYSTEMD_FILES := cyrus-imapd.service

.PHONY: all install uninstall check help

all: help

help:
	@echo "Cyrus IMAP configuration installer"
	@echo ""
	@echo "Targets:"
	@echo "  make install       Install config, PAM snippets, and local systemd unit"
	@echo "  make check         Show install destinations"
	@echo "  make uninstall     Remove files installed by this Makefile"
	@echo ""
	@echo "Variables:"
	@echo "  DESTDIR=/path      Stage files below /path"
	@echo "  POSTOFFICE_CONFIG  JSON path (default: package-data src/postoffice/postoffice.json)"
	@echo "  POSTOFFICE_ADMIN_MONIKER=jam  Renderer override for an explicit host admin"
	@echo ""
	@echo "Example:"
	@echo "  sudo make install POSTOFFICE_ADMIN_MONIKER=your-cyrus-admin"
	@echo "  sudo make install POSTOFFICE_ADMIN_MONIKER=jam  # explicit Minotaur admin"

install: $(CONFIG_FILES) $(PAM_FILES) $(SHARED_PAM_TEMPLATE) $(SYSTEMD_FILES)
	@echo "Installing Cyrus configuration to standard system paths..."
	@install -d -m 755 "$(ETCDIR)" "$(PAM_ETCDIR)" "$(SYSTEMD_DIR)"
	@install -o root -g mail -m 640 cyrus.conf "$(ETCDIR)/cyrus.conf"
	@echo "  -> $(ETCDIR)/cyrus.conf"
	@python3 render_imapd_conf.py --source imapd.conf --config "$(POSTOFFICE_CONFIG)" --output "$(ETCDIR)/imapd.conf"
	@chown root:mail "$(ETCDIR)/imapd.conf"
	@chmod 640 "$(ETCDIR)/imapd.conf"
	@echo "  -> $(ETCDIR)/imapd.conf"
	@install -o root -g mail -m 640 imapd.annotations "$(ETCDIR)/imapd.annotations"
	@echo "  -> $(ETCDIR)/imapd.annotations"
	@install -o root -g root -m 644 pam.d-imap "$(PAM_ETCDIR)/imap"
	@echo "  -> $(PAM_ETCDIR)/imap"
	@if [ -e "$(PAM_ETCDIR)/bbsengine6" ]; then \
		echo "  -> Preserving existing shared $(PAM_ETCDIR)/bbsengine6"; \
	else \
		install -o root -g root -m 644 pam.d-bbsengine6 "$(PAM_ETCDIR)/bbsengine6"; \
		echo "  -> Installed shared $(PAM_ETCDIR)/bbsengine6 (review helper path first)"; \
	fi
	@install -o root -g root -m 644 cyrus-imapd.service "$(SYSTEMD_DIR)/cyrus-imapd.service"
	@echo "  -> $(SYSTEMD_DIR)/cyrus-imapd.service"
	@echo ""
	@echo "Files installed. Review certificate, PAM, and data-directory prerequisites."
	@echo "No service restart or mailbox database initialization was performed."
	@echo "After review: systemctl daemon-reload; initialize a new Cyrus store if needed; then enable/start cyrus-imapd."

uninstall:
	@echo "Removing Cyrus files installed by this Makefile..."
	@rm -f "$(ETCDIR)/cyrus.conf" "$(ETCDIR)/imapd.conf" "$(ETCDIR)/imapd.annotations"
	@rm -f "$(PAM_ETCDIR)/imap"
	@rm -f "$(SYSTEMD_DIR)/cyrus-imapd.service"
	@echo "Leaving shared /etc/pam.d/bbsengine6 and operator data untouched."
	@echo "Run systemctl daemon-reload after reviewing/removing the local unit."

check:
	@echo "Cyrus configuration install destinations:"
	@echo "  imapd.conf          -> $(ETCDIR)/imapd.conf (rendered admins: from $(POSTOFFICE_CONFIG))"
	@echo "  cyrus.conf          -> $(ETCDIR)/cyrus.conf"
	@echo "  imapd.annotations   -> $(ETCDIR)/imapd.annotations"
	@echo "  PAM IMAP service    -> $(PAM_ETCDIR)/imap"
	@echo "  PAM BBS service     -> $(PAM_ETCDIR)/bbsengine6 (install only if missing)"
	@echo "  systemd unit        -> $(SYSTEMD_DIR)/cyrus-imapd.service"
