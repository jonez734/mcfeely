# conftest.py
# Pytest configuration for Postoffice.
# Tests use the Python interpreter that launched pytest; activate any venv
# normally and invoke `python -m pytest` from it.

import os

# These are manual, credentialed Cyrus probes rather than pytest unit tests.
# `collect_ignore` is a pytest conftest global, not a pyproject config option.
collect_ignore = [
    "imap_test_admin.py",
    "imap_test_create_folder.py",
    "imap_test_create_mailbox_with_acl.py",
    "imap_test_delete_mailbox.py",
    "imap_test_list_mailboxes.py",
    "imap_test_list_messages.py",
    "imap_test_login.py",
    "imap_test_send.py",
    "testimap.py",
]

os.environ.setdefault("JAM_IMAP_PASSWORD", "")
os.environ.setdefault("CYRUS_ADMIN_PASSWORD", "")


def pytest_addoption(parser):
    parser.addoption(
        "--postoffice-databasename",
        action="store",
        default=os.environ.get("POSTOFFICE_DATABASENAME", ""),
        help="PostgreSQL database name for integrated tests (zoid6, etc.)",
    )


def pytest_collectstart(collector):
    value = collector.config.getoption("--postoffice-databasename")
    if value:
        os.environ["POSTOFFICE_DATABASENAME"] = value
