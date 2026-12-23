# Postoffice `menu_next` migration

## Plan

- [x] Convert the Postoffice main menu in `src/postoffice/__main__.py` to `read_menu(mode="line")`; normalize exit keys and preserve sysop/non-sysop options.
- [x] Convert root and nested command menus in `cyrus_admin.py`, `projects.py`, `address.py`, `address_domain.py`, and `address_manager.py` to line mode.
- [x] Replace direct `Listbox` domain/address/mailbox pickers with `read_menu(mode="listbox")`; return selected records through option actions and `Choice.result`.
- [x] Replace the raw `getch()` message claim/unclaim prompt with explicit menu choices, including an explicit Back action.
- [x] Wire typed `?`/`help` and `KEY_F1` to menu help; listboxes have no Help row and advertise `?`/F1 in a temporary bottombar fragment.
- [x] Convert `PasswordManager`'s raw `1a`/`2b` menu to line mode, even though its `run()` method is not currently wired into the CLI.
- [x] Keep scalar text entry and confirmation prompts as `inputstring`/`inputboolean`; keep passwords on masked `inputpassword` prompts.
- [x] Update TUI tests for lowercase line-mode keys, listbox result/cancel behavior, sysop-specific choices, and password masking.
- [x] Update the frontend seam spec to document `menu_next` usage across the TUI.
- [x] Run focused and broad tests; verify no navigation menus or entity pickers still use legacy `inputchoice`, raw `input()`, `getch()`, or direct `Listbox`.

## Contracts and implementation notes

- Line mode returns a lowercase `Choice.key`, does not run `MenuOption.action`, and does not render options automatically; callers must retain or add menu text and dispatch explicitly.
- Listbox mode returns an uppercase key, runs the selected option's action, and exposes its return value as `Choice.result`.
- Use line mode for commands and categorical selections; use listbox mode for choosing records such as domains, addresses, mailboxes, and messages.
- In listbox mode, Escape and `X`/`x` choose the configured visible default (or return an empty choice); don't use `x` as a normal data-row shortcut.
- Do not pass password secrets through menu options. Keep `inputpassword` and scalar/confirmation prompts as appropriate.
- The message mailbox/message list uses the shared paged listbox helper; its action prompt now has explicit claim/back choices.

## Progress

Focused TUI contract checks: 85 passed; bbsengine6 listbox-menu tests: 8 passed. The full non-integration suite passed in
`/home/jam/.venv` with 521 passed, 10 skipped, and 49 deselected. A source scan
found no remaining legacy menu/input calls in Postoffice TUI or `__main__.py`.

```bash
PYTHONPATH=src python3.12 -m pytest -q \
  tests/test_menu_next_tui.py \
  tests/test_message_interface.py \
  tests/test_tui_functional.py \
  tests/test_main_api.py \
  tests/test_postoffice_manual_check.py
```
