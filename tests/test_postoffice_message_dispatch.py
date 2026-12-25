"""Postoffice delegates Trouble to the shared BBS message inbox."""

from argparse import Namespace
from unittest.mock import patch

from postoffice import __main__ as postoffice_main
from postoffice import lib as postoffice_lib


def test_postoffice_lib_runmodule_accepts_a_target_package():
    args = Namespace(debug=False)
    with patch.object(postoffice_lib.module, "check", return_value=True) as check, patch.object(
        postoffice_lib.module, "runmodule", return_value=True
    ) as run:
        assert postoffice_lib.runmodule(
            args,
            "inbox",
            package="bbsengine6.message",
            moniker="jam",
            is_sysop=True,
        ) is True

    target = "bbsengine6.message.inbox"
    check.assert_called_once_with(args, target, moniker="jam", is_sysop=True)
    run.assert_called_once_with(args, target, moniker="jam", is_sysop=True)


def test_trouble_handler_dispatches_existing_inbox_with_authenticated_context():
    args = Namespace(
        loginid="jam",
        _session_moniker="jam",
        _bed_token="bed-token",
        issuperuser=True,
    )
    with patch.object(postoffice_main.postoffice_lib, "runmodule", return_value=True) as run:
        assert postoffice_main.handle_messages(args) == 0

    run.assert_called_once_with(
        args,
        "inbox",
        package="bbsengine6.message",
        moniker="jam",
        is_sysop=True,
    )
