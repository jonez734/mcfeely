"""Postoffice adapter for Bed's shared session authentication utility."""

from __future__ import annotations

from typing import Any

from bbsengine6 import io

BED_AUTH_MIN_VERSION = "0.6.0.dev20261218164342"


def _load_bed_authenticate():
    """Load Bed's shared session API or explain an outdated/missing install."""
    try:
        from bed.util import authenticate
    except ModuleNotFoundError as exc:
        if exc.name not in {"bed", "bed.util"}:
            raise
        raise RuntimeError(
            "Bed's shared auth API (bed.util.authenticate) is unavailable. "
            f"Postoffice requires bed>={BED_AUTH_MIN_VERSION}; install/update Bed "
            "in the same Python environment that runs postoffice; updating a "
            "different zoid6 or Bed daemon venv does not update this CLI environment."
        ) from exc
    return authenticate


def buildargs(args: Any = None, *, parser=None, **kwargs):
    """Register Bed's shared token-file/account selectors on the CLI parser."""
    if parser is not None:
        from bed.tools import _token

        _token.build_token_file_arg(parser)
    if args is not None:
        if not hasattr(args, "token_file"):
            args.token_file = None
        if not hasattr(args, "account"):
            args.account = None
    return None


def authenticate(args: Any) -> str | None:
    """Return the Bed-authenticated member, prompting if its token is invalid."""
    try:
        bed_authenticate = _load_bed_authenticate()
        status, token, moniker = bed_authenticate(
            title="postoffice auth",
            store_token=True,
            moniker=getattr(args, "loginid", None) or "",
            token_file=getattr(args, "token_file", None),
            account=getattr(args, "account", None),
            debug=bool(getattr(args, "verbose", False)),
        )
    except Exception as exc:
        io.echo(f"postoffice: Bed authentication failed: {exc}", level="error")
        return None

    if status != "ok" or not token or not moniker:
        io.echo(f"postoffice: sign-in refused ({status})", level="error")
        return None
    args._bed_token = str(token)
    args._session_moniker = str(moniker)
    return str(moniker)
