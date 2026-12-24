#!/usr/bin/env python3
"""Render the Cyrus admins directive from Postoffice configuration."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import tempfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_MODULE_PATH = PROJECT_ROOT / "src" / "postoffice" / "config.py"
PACKAGE_CONFIG_PATH = PROJECT_ROOT / "src" / "postoffice" / "postoffice.json"
CONFIG_SPEC = importlib.util.spec_from_file_location(
    "postoffice_install_config", CONFIG_MODULE_PATH
)
if CONFIG_SPEC is None or CONFIG_SPEC.loader is None:
    raise RuntimeError(f"Could not load Postoffice config helpers from {CONFIG_MODULE_PATH}")
CONFIG_MODULE = importlib.util.module_from_spec(CONFIG_SPEC)
CONFIG_SPEC.loader.exec_module(CONFIG_MODULE)
render_cyrus_admins_config = CONFIG_MODULE.render_cyrus_admins_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).with_name("imapd.conf"),
        help="Source Cyrus imapd.conf template",
    )
    configured_path = os.environ.get("POSTOFFICE_CONFIG_FILE")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(configured_path) if configured_path else PACKAGE_CONFIG_PATH,
        help="Postoffice JSON configuration (default: packaged postoffice.json)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Rendered Cyrus config path",
    )
    options = parser.parse_args(argv)

    try:
        config = json.loads(options.config.read_text(encoding="utf-8")) if options.config.is_file() else {}
        template = options.source.read_text(encoding="utf-8")
        rendered = render_cyrus_admins_config(template, config)
        options.output.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{options.output.name}.",
            dir=str(options.output.parent),
            text=True,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output:
                output.write(rendered)
            os.chmod(temporary_name, 0o640)
            os.replace(temporary_name, options.output)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
    except Exception as exc:
        parser.exit(1, f"Failed to render Cyrus admin configuration: {exc}\n")

    print(f"Rendered Cyrus admins directive to {options.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
