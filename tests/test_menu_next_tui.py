from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bbsengine6.menu_next import Choice, MenuOption
from postoffice import __main__ as postoffice_main
from postoffice.tui.address import run as address_run
from postoffice.tui.address_domain import run as address_domain_run
from postoffice.tui.cyrus_admin import CyrusAdmin
from postoffice.tui.menu import read_line_menu, read_listbox_items
from postoffice.tui.password_manager import PasswordManager
from postoffice.tui.projects import run as projects_run


def test_read_line_menu_binds_postoffice_args_to_inputstring():
    args = SimpleNamespace(loginid="alice")
    option = MenuOption("a", "Action")
    with patch("postoffice.tui.menu.inputstring", return_value="a") as inputstring:
        with patch(
            "postoffice.tui.menu.read_menu", return_value=Choice("a")
        ) as read_menu:
            choice = read_line_menu(args, "Action: ", (option,), default="a")

            assert choice == Choice("a")
            assert read_menu.call_args.kwargs["mode"] == "line"
            assert read_menu.call_args.kwargs["state"] is args
            reader = read_menu.call_args.kwargs["reader"]
            verify = lambda _line: True
            assert reader("Action: ", verify=verify, completer=None, help=None) == "a"

    assert inputstring.call_args.args == ("Action: ",)
    assert inputstring.call_args.kwargs == {
        "args": args,
        "verify": verify,
        "completer": None,
        "help": None,
    }


def test_read_listbox_items_pages_and_returns_selected_record():
    args = SimpleNamespace(loginid="alice")
    calls = []

    def fake_read_menu(prompt, options, **kwargs):
        calls.append((prompt, options, kwargs))
        assert kwargs["mode"] == "listbox"
        assert kwargs["listbox_args"] is args
        if len(calls) == 1:
            next_page = next(option for option in options if option.letter == "n")
            return Choice("N", result=next_page.action(args))
        assert any(option.label == "Previous page" for option in options)
        selected = next(option for option in options if option.label == "row 27")
        return Choice(selected.letter.upper(), result=selected.action(args))

    with patch("postoffice.tui.menu.read_menu", side_effect=fake_read_menu):
        selected = read_listbox_items(
            args,
            title="Test rows",
            prompt="Select: ",
            entries=[(f"row {index}", index) for index in range(30)],
        )

    assert selected == 27
    assert len(calls) == 2
    assert calls[0][2]["listbox_title"] == "Test rows"


def test_read_listbox_items_returns_none_on_cancel():
    args = SimpleNamespace()
    with patch(
        "postoffice.tui.menu.read_menu",
        return_value=Choice("X", result=("cancel", None)),
    ):
        assert read_listbox_items(args, "Rows", "Select: ", [("row", 1)]) is None


def test_read_listbox_items_rejects_invalid_page_size():
    with pytest.raises(ValueError, match="page_size"):
        read_listbox_items(SimpleNamespace(), "Rows", "Select: ", [("row", 1)], page_size=0)


def test_password_manager_uses_menu_next_and_preserves_legacy_aliases():
    args = SimpleNamespace(loginid="alice", issuperuser=False)
    manager = PasswordManager(args)
    with patch(
        "postoffice.tui.password_manager.read_line_menu", return_value=Choice("x")
    ) as read_menu, patch("postoffice.tui.password_manager.echo"):
        assert manager.run() == 0

    options = read_menu.call_args.args[2]
    inbound = next(option for option in options if option.letter == "a")
    assert "1a" in inbound.aliases
    assert read_menu.call_args.args[1] == "Password manager> "


def test_sysop_personal_password_action_selects_type_then_uses_masked_setter():
    args = SimpleNamespace(loginid="sysop", issuperuser=True)
    manager = PasswordManager(args)
    with patch.object(manager, "_choose_password_type", return_value="outbound"):
        with patch.object(manager, "_set_personal_password") as set_password:
            manager._handle_choice("a")
    set_password.assert_called_once_with("outbound")


def test_main_menu_uses_line_mode_and_hides_sysop_entries_from_members():
    args = SimpleNamespace(loginid="alice", issuperuser=False)
    with patch.object(postoffice_main.startup, "get_encryption_key", return_value="key"):
        with patch.object(postoffice_main.database, "getpool", return_value=object()):
            with patch.object(postoffice_main, "_apply_imap_settings"):
                with patch.object(postoffice_main, "check_sysop_flag", return_value=False):
                    with patch.object(postoffice_main, "echo"):
                        with patch.object(postoffice_main.util, "heading"):
                            with patch.object(
                                postoffice_main,
                                "read_line_menu",
                                return_value=Choice("x"),
                            ) as read_menu:
                                assert postoffice_main.handle_menu(args) == 0

    options = read_menu.call_args.args[2]
    assert [option.letter for option in options] == ["t", "n", "x"]


def test_main_menu_exposes_sysop_routes_only_to_sysops():
    args = SimpleNamespace(loginid="sysop", issuperuser=True)
    with patch.object(postoffice_main.startup, "get_encryption_key", return_value="key"):
        with patch.object(postoffice_main.database, "getpool", return_value=object()):
            with patch.object(postoffice_main, "_apply_imap_settings"):
                with patch.object(postoffice_main, "check_sysop_flag", return_value=True):
                    with patch.object(postoffice_main, "echo"):
                        with patch.object(postoffice_main.util, "heading"):
                            with patch.object(
                                postoffice_main,
                                "read_line_menu",
                                return_value=Choice("x"),
                            ) as read_menu:
                                assert postoffice_main.handle_menu(args) == 0

    options = read_menu.call_args.args[2]
    assert [option.letter for option in options] == ["t", "n", "m", "a", "x"]


def test_cyrus_admin_menu_uses_menu_next_and_keeps_default_action():
    args = SimpleNamespace(loginid="sysop", issuperuser=True)
    with patch("postoffice.tui.cyrus_admin.database.getpool", return_value=MagicMock()):
        with patch("postoffice.tui.cyrus_admin.echo"):
            with patch("postoffice.tui.cyrus_admin.heading"):
                with patch(
                    "postoffice.tui.cyrus_admin.read_line_menu",
                    return_value=Choice("x"),
                ) as read_menu:
                    assert CyrusAdmin(args).run() == 0

    assert [option.letter for option in read_menu.call_args.args[2]] == [
        "a",
        "c",
        "s",
        "m",
        "x",
    ]
    assert read_menu.call_args.kwargs["default"] == "m"


def test_projects_menu_uses_menu_next():
    args = SimpleNamespace(loginid="sysop", issuperuser=True)
    pool = MagicMock()
    with patch("postoffice.tui.projects.database.getpool", return_value=pool):
        with patch("postoffice.tui.projects.echo"):
            with patch("postoffice.tui.projects.heading"):
                with patch(
                    "postoffice.tui.projects.read_line_menu",
                    return_value=Choice("x"),
                ) as read_menu:
                    assert projects_run(args, "sysop") == 0

    assert [option.letter for option in read_menu.call_args.args[2]] == [
        "l",
        "a",
        "c",
        "i",
        "e",
        "d",
        "h",
        "x",
    ]
    pool.closeall.assert_called_once()


def test_address_and_domain_roots_use_line_menus():
    args = SimpleNamespace(loginid="alice")
    with patch("postoffice.tui.address.echo"), patch(
        "postoffice.tui.address.heading"
    ), patch("postoffice.tui.address.read_line_menu", return_value=Choice("x")) as address_menu:
        assert address_run(args, "alice", pool=MagicMock(), domain_id=7, domain_name="example.org") == 0

    assert [option.letter for option in address_menu.call_args.args[2]][-1] == "x"

    with patch("postoffice.tui.address_domain.echo"), patch(
        "postoffice.tui.address_domain.heading"
    ), patch("postoffice.tui.address_domain.read_line_menu", return_value=Choice("q")) as domain_menu:
        assert address_domain_run(args, "alice", pool=MagicMock()) == 0

    domain_options = domain_menu.call_args.args[2]
    assert any(option.letter == "x" for option in domain_options)
    assert any(option.letter == "q" for option in domain_options)


def test_password_manager_sysop_menu_uses_menu_next_and_legacy_aliases():
    args = SimpleNamespace(loginid="sysop", issuperuser=True)
    manager = PasswordManager(args)
    with patch("postoffice.tui.password_manager.echo"):
        with patch(
            "postoffice.tui.password_manager.read_line_menu",
            return_value=Choice("x"),
        ) as read_menu:
            assert manager.run() == 0

    options = read_menu.call_args.args[2]
    assert [option.letter for option in options] == ["a", "b", "c", "d", "e", "f", "x"]
    assert "1a" in options[0].aliases
    assert "2a" in options[3].aliases
