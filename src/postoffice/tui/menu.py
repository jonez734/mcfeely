"""Small adapters for using bbsengine6.menu_next from Postoffice TUIs."""

from __future__ import annotations

import sys
from dataclasses import replace
from string import ascii_lowercase
from typing import Any, Iterable

from bbsengine6 import bottombar
from bbsengine6.io import echo, inputstring
from bbsengine6.menu_next import MenuOption, read_menu


_LISTBOX_KEYS = tuple(
    letter for letter in ascii_lowercase if letter not in {"n", "p", "x"}
)


def _help_text(
    title: str,
    options: tuple[MenuOption, ...],
    detail: str | None,
    *,
    key_mode: bool = False,
) -> str:
    lines = [title]
    if detail:
        lines.extend(("", detail))
    lines.extend(("", "Options:"))
    for option in options:
        aliases = ", ".join(str(alias) for alias in option.aliases)
        suffix = f" (aliases: {aliases})" if aliases else ""
        lines.append(f"  {option.letter}: {option.label}{suffix}")
    lines.extend(
        ("", "Help: press F1.")
        if key_mode
        else ("", "Help: type ? or help, or press F1.")
    )
    return "\n".join(lines)


def _show_help_screen(args: Any, text: str) -> None:
    echo("")
    for line in text.splitlines():
        echo(line)
    echo("")
    inputstring("Press RETURN to continue", args=args)


def _repaint_bottombar_if_tty() -> None:
    """Refresh the help fragment only when a real terminal is available."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    try:
        bottombar.repaint()
    except Exception:
        # A decorative help hint must not make listbox selection fail.
        pass


def read_line_menu(
    args: Any,
    prompt: str,
    options: Iterable[MenuOption],
    *,
    default: str = "",
    help: Any = None,
    title: str = "Menu help",
):
    """Read a typed command with typed/F1 help using the caller's terminal."""
    menu_options = tuple(options)

    def help_text() -> str:
        detail = help() if callable(help) else help
        return _help_text(
            title,
            menu_options,
            detail if isinstance(detail, str) else None,
        )

    def reader(text: str, **kwargs):
        verify = kwargs.pop("verify", None)
        kwargs.pop("help", None)

        def f1_help() -> str:
            return help_text()

        def verify_with_help(line: str, **verify_kwargs) -> bool:
            if line.strip().lower() in {"?", "help"}:
                return True
            return verify(line, **verify_kwargs) if verify is not None else True

        while True:
            line = inputstring(
                text,
                args=args,
                verify=verify_with_help,
                help=f1_help,
                **kwargs,
            )
            if line.strip().lower() in {"?", "help"}:
                _show_help_screen(args, help_text())
                continue
            return line

    return read_menu(
        prompt,
        menu_options,
        state=args,
        default=default,
        help=help,
        reader=reader,
        mode="line",
    )


def read_key_menu(
    args: Any,
    prompt: str,
    options: Iterable[MenuOption],
    *,
    default: str = "",
    help: Any = None,
    title: str = "Menu help",
):
    """Read a one-key choice menu with display and F1 help from its options.

    Only one-character aliases are accepted in key mode. Multi-word aliases
    remain available to line-mode callers but cannot be entered as one key.
    The returned key is lowercase so existing application dispatchers remain
    case-independent even though ``inputchoice`` reads uppercase keys.
    """
    menu_options = tuple(
        replace(
            option,
            aliases=tuple(alias for alias in option.aliases if len(str(alias)) == 1),
        )
        for option in options
    )
    if any(option.parser is not None or option.subcommands for option in menu_options):
        raise ValueError("key mode only supports one-key options without parsers/subcommands")

    detail = help() if callable(help) else help
    help_text = _help_text(
        title,
        menu_options,
        detail if isinstance(detail, str) else None,
        key_mode=True,
    )
    for option in menu_options:
        keys = "/".join(
            [option.letter.upper(), *(str(alias).upper() for alias in option.aliases)]
        )
        echo(f"[{keys}] {option.label}")

    choice = read_menu(
        prompt,
        menu_options,
        state=args,
        default=default,
        help=help_text,
        mode="key",
    )
    if not isinstance(choice.key, str):
        return choice
    return replace(choice, key=choice.key.lower())


def read_listbox_items(
    args: Any,
    title: str,
    prompt: str,
    entries: Iterable[tuple[str, Any]],
    *,
    page_size: int | None = None,
    help: str | None = None,
) -> Any | None:
    """Choose an item from a paged menu_next listbox.

    The page reserves ``n``/``p``/``x`` for next, previous, and cancel. A
    selected entry is returned as supplied; cancel or an empty list returns
    ``None``.
    """
    rows = list(entries)
    if not rows:
        return None

    size = len(_LISTBOX_KEYS) if page_size is None else page_size
    if size < 1 or size > len(_LISTBOX_KEYS):
        raise ValueError(f"page_size must be between 1 and {len(_LISTBOX_KEYS)}")

    help_screen = "\n".join(
        (
            title,
            help or "Use arrows/Enter or a row shortcut to select an item.",
            "Help: ? or F1. Pages: n/p. Cancel: Esc or x.",
        )
    )

    def show_help() -> None:
        _show_help_screen(args, help_screen)

    def choose_item() -> Any | None:
        page = 0
        final_page = (len(rows) - 1) // size
        while True:
            start = page * size
            current = rows[start : start + size]
            options = [
                MenuOption(
                    key,
                    label,
                    action=lambda _state, value=value: ("item", value),
                )
                for key, (label, value) in zip(_LISTBOX_KEYS, current)
            ]
            if page > 0:
                options.append(
                    MenuOption("p", "Previous page", action=lambda _state: ("page", -1))
                )
            if page < final_page:
                options.append(
                    MenuOption("n", "Next page", action=lambda _state: ("page", 1))
                )
            options.append(
                MenuOption("x", "Cancel", action=lambda _state: ("cancel", None))
            )

            choice = read_menu(
                prompt,
                options,
                state=args,
                mode="listbox",
                listbox_args=args,
                listbox_title=title,
                default="x",
                help=show_help,
            )
            result = choice.result
            if not isinstance(result, tuple) or not result:
                return None
            if result[0] == "item":
                return result[1]
            if result[0] == "cancel":
                return None
            if result[0] == "page":
                page = max(0, min(page + int(result[1]), final_page))

    def help_keys_fragment(**_kwargs) -> str:
        return "?: Help | F1: Help | Esc: Cancel"

    registered = False
    try:
        bottombar.register_bottombar_fragment(help_keys_fragment)
        registered = True
        _repaint_bottombar_if_tty()
        return choose_item()
    finally:
        if registered:
            bottombar.unregister_bottombar_fragment(help_keys_fragment)
            _repaint_bottombar_if_tty()


__all__ = ["read_key_menu", "read_line_menu", "read_listbox_items"]
