# tests/test_postoffice_startup_guard.py
# Tests for the read-only Postoffice startup guard at the top of
# postoffice.__main__.main and the postoffice module's startup hook.
#
# Postoffice dispatches startup and install through bbsengine6.module.run().
# The startup hook is read-only; explicit install is the only DDL path.

import argparse
import os
import sys
import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def _make_parsed_args(command="menu", **overrides):
    args = argparse.Namespace()
    args.command = command
    args.version = False
    args.verbose = False
    args.debug = False
    args.loginid = None
    args.databasename = "zoid6"
    for k, v in overrides.items():
        setattr(args, k, v)
    return args


class TestPostofficeMainRunsStartupGuard(unittest.TestCase):
    """Normal CLI invokes the Postoffice read-only check before handlers."""

    def test_startup_guard_runs_before_subcommand(self):
        from postoffice import __main__ as postoffice_main

        with patch(
            "bbsengine6.module.run", return_value=True
        ) as mock_run, \
             patch("postoffice.auth.authenticate", return_value="jam"), \
             patch.object(postoffice_main.database, "context_pool", return_value=nullcontext(object())), \
             patch.object(postoffice_main, "check_sysop_flag", return_value=False), \
             patch.dict(
                 postoffice_main.COMMAND_REGISTRY,
                 {"menu": postoffice_main.CommandSpec(MagicMock(return_value=True), "test menu", bed_auth=True)},
             ) as registry:
            mock_handler = registry["menu"].handler
            parsed = _make_parsed_args(command="menu")
            postoffice_main.main(parsed)

        # Startup guard was called.
        self.assertTrue(mock_run.called)
        # First positional call args: (parsed, "startup").
        first_call = mock_run.call_args_list[0]
        self.assertEqual(first_call[0][0], parsed)
        self.assertEqual(first_call[0][1], "startup")
        self.assertEqual(first_call[1].get("package"), "postoffice")
        # Subcommand handler ran AFTER the startup guard.
        self.assertTrue(mock_handler.called)

    def test_startup_failure_aborts_subcommand(self):
        from postoffice import __main__ as postoffice_main

        with patch(
            "bbsengine6.module.run", return_value=False
        ) as mock_run, \
             patch("postoffice.auth.authenticate", return_value="jam"), \
             patch.dict(
                 postoffice_main.COMMAND_REGISTRY,
                 {"menu": postoffice_main.CommandSpec(MagicMock(return_value=True), "test menu", bed_auth=True)},
             ) as registry, \
             patch("postoffice.__main__.echo"):
            mock_handler = registry["menu"].handler
            parsed = _make_parsed_args(command="menu")
            result = postoffice_main.main(parsed)

        # Startup guard was called.
        self.assertTrue(mock_run.called)
        # Subcommand handler did NOT run.
        self.assertFalse(mock_handler.called)
        # main() returned False (failure).
        self.assertFalse(result)

    def test_version_skips_startup_guard(self):
        """--version should not run the startup chain (no DB needed)."""
        from postoffice import __main__ as postoffice_main

        with patch(
            "bbsengine6.module.run", return_value=True
        ) as mock_run, \
             patch("postoffice.__main__.echo"):
            parsed = _make_parsed_args(command="menu", version=True)
            result = postoffice_main.main(parsed)

        # No startup guard for --version.
        self.assertFalse(mock_run.called)
        self.assertTrue(result)


class TestPostofficeStartupHook(unittest.TestCase):
    """postoffice (the package) exposes ``init`` as its bbsengine6
    module-conventional hook, matching casino's pattern. It delegates
    to startup.verify_startup when given a pool."""

    def test_package_has_init_hook(self):
        import postoffice
        self.assertTrue(hasattr(postoffice, "init"))
        self.assertTrue(callable(postoffice.init))

    def test_package_init_with_no_pool_returns_true(self):
        """When no pool is supplied, init returns True (nothing to do)."""
        import postoffice
        result = postoffice.init(MagicMock(), pool=None)
        self.assertTrue(result)

    def test_package_init_delegates_to_verify_startup(self):
        """When a pool is supplied, init delegates to startup.verify_startup."""
        import postoffice
        postoffice_startup_mod = sys.modules["postoffice.startup"]

        mock_args = MagicMock()
        mock_pool = MagicMock()

        with patch.object(
            postoffice_startup_mod, "verify_startup", return_value=True
        ) as mock_verify_startup:
            result = postoffice.init(mock_args, pool=mock_pool)

        mock_verify_startup.assert_called_once_with(mock_args, pool=mock_pool)
        self.assertTrue(result)

    def test_package_init_returns_false_on_delegate_failure(self):
        import postoffice
        postoffice_startup_mod = sys.modules["postoffice.startup"]

        mock_args = MagicMock()
        mock_pool = MagicMock()

        with patch.object(
            postoffice_startup_mod, "verify_startup", return_value=False
        ):
            result = postoffice.init(mock_args, pool=mock_pool)

        self.assertFalse(result)


class TestPostofficeStartupMainDelegate(unittest.TestCase):
    """postoffice.startup.main() is a thin delegate that calls
    verify_startup(). This is the read-only startup path; DDL is reserved
    for the explicit install module dispatched by bbsengine6.module.run()."""

    def test_main_delegates_to_startup_main(self):
        postoffice_startup_mod = sys.modules["postoffice.startup"]

        mock_args = MagicMock()
        with patch.object(
            postoffice_startup_mod, "verify_startup", return_value=True
        ) as mock_verify_startup:
            result = postoffice_startup_mod.main(mock_args, conn="fake-conn")

        mock_verify_startup.assert_called_once_with(
            mock_args, conn="fake-conn"
        )
        self.assertTrue(result)

    def test_main_returns_false_on_delegate_failure(self):
        postoffice_startup_mod = sys.modules["postoffice.startup"]

        mock_args = MagicMock()
        with patch.object(
            postoffice_startup_mod, "verify_startup", return_value=False
        ):
            result = postoffice_startup_mod.main(mock_args)

        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
