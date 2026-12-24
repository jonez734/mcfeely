"""The wheel filename version must be extracted independently of metadata."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAKEFILE = ROOT / "Makefile"


def test_verify_install_extracts_version_from_wheel_filename():
    text = MAKEFILE.read_text(encoding="utf-8")
    assert "WHEEL_NAME=$${WHEEL##*/}" in text
    assert "EXPECTED_FROM_FILENAME=$${WHEEL_NAME#$$pkg-}" in text
    assert "EXPECTED_FROM_FILENAME=$${EXPECTED_FROM_FILENAME%-py3-none-any.whl}" in text

    script = (
        "pkg=postoffice; "
        "WHEEL=/tmp/postoffice-0.0.1.dev202612232206-py3-none-any.whl; "
        "WHEEL_NAME=${WHEEL##*/}; "
        "EXPECTED_FROM_FILENAME=${WHEEL_NAME#$pkg-}; "
        "EXPECTED_FROM_FILENAME=${EXPECTED_FROM_FILENAME%-py3-none-any.whl}; "
        "printf '%s' \"$EXPECTED_FROM_FILENAME\""
    )
    result = subprocess.run(
        ["bash", "-c", script], check=True, capture_output=True, text=True
    )
    assert result.stdout == "0.0.1.dev202612232206"
