"""Small adapters for using bbsengine6.menu_next from Postoffice TUIs."""

from __future__ import annotations

from string import ascii_lowercase
from typing import Any, Iterable

from bbsengine6.io import inputstring
from bbsengine6.menu_next import MenuOption, read_menu


_LISTBOX_KEYS = tuple(letter for letter in ascii_lowercase if letter not in {"n", "p", "x"})


def read_line_menu(
    args: Any,
    prompt: str,
    options: Iterable[MenuOption],
    *,
    default: str = "",
    help: Any = None,
):
    """Read a typed command through menu_next using the caller's terminal args."""

    def reader(text: str, **kwargs):
        return inputstring(text, args=args, **kwargs)

    return read_menu(
        prompt,
        options,
        state=args,
        default=default,
        help=help,
        reader=reader,
        mode="line",
    )


def read_listbox_items(
    args: Any,
    title: str,
    prompt: str,
    entries: Iterable[tuple[str, Any]],
    *,
    page_size: int | None = None,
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
        options.append(MenuOption("x", "Cancel", action=lambda _state: ("cancel", None)))

        choice = read_menu(
            prompt,
            options,
            state=args,
            mode="listbox",
            listbox_args=args,
            listbox_title=title,
            default="x",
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


__all__ = ["read_line_menu", "read_listbox_items"]
