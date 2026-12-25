# postoffice/config.py
# Configuration for postoffice service

import json
import os
import re
from importlib import resources
from pathlib import Path
from typing import Any, Dict, Optional


def get_package_data_path(filename: str) -> Path:
    """Get path to a file in the bed package data directory."""
    try:
        import importlib.resources
        return Path(str(importlib.resources.files("bed")) + "/data/" + filename)
    except (ModuleNotFoundError, TypeError):
        return Path("/etc/bed") / filename


def _merge_bed_defaults(base: Dict[str, Any], bed_config: Dict[str, Any]) -> Dict[str, Any]:
    """Merge Bed defaults without inheriting Bed's database credentials.

    Bed's ``database.user`` and ``database.password`` belong to the daemon.
    Postoffice is an invoking-user CLI and should use the current OS/database
    role unless its own configuration or environment explicitly overrides it.
    """
    bed_overlay = dict(bed_config)
    database_config = bed_overlay.get("database")
    if isinstance(database_config, dict):
        safe_database_config = dict(database_config)
        safe_database_config.pop("user", None)
        safe_database_config.pop("password", None)
        if safe_database_config:
            bed_overlay["database"] = safe_database_config
        else:
            bed_overlay.pop("database", None)
    return _merge_config(base, bed_overlay)


def load_postoffice_defaults() -> Dict[str, Any]:
    """Load Postoffice defaults and safe Bed defaults, excluding Bed DB credentials."""
    config: Dict[str, Any] = {}
    try:
        resource = resources.files("postoffice").joinpath("postoffice.json")
        if resource.is_file():
            config = json.loads(resource.read_text(encoding="utf-8"))
    except (ModuleNotFoundError, OSError, TypeError, json.JSONDecodeError):
        pass

    bed_json_path = get_package_data_path("bed.json")
    if bed_json_path.exists():
        with open(bed_json_path) as f:
            config = _merge_bed_defaults(config, json.load(f))
    return config


def get_postoffice_config(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Get postoffice configuration from explicit sources.

    When ``config`` is provided, returns its ``postoffice`` sub-dict.
    Otherwise loads explicit configuration (env vars, env-derived
    mailboxes, overrides) without merging bed.json defaults.
    """
    if config is not None:
        return config.get("postoffice", {})

    return load_explicit_config().get("postoffice", {})


def get_postoffice_database_name(
    config: Optional[Dict[str, Any]] = None,
    *,
    required: bool = True,
) -> Optional[str]:
    """Return the configured Postoffice database name.

    Environment overrides follow the standard database CLI contract:
    ``POSTOFFICE_DATABASE`` first, then ``BBSENGINE6_DBNAME``, then the
    package/config ``database.name`` value.
    """
    root = (
        load_config(config_file=os.environ.get("POSTOFFICE_CONFIG_FILE"))
        if config is None
        else config
    )
    database_config = root.get("database", {})
    if not isinstance(database_config, dict):
        raise ValueError("database config section must be an object")

    value = (
        os.environ.get("POSTOFFICE_DATABASE")
        or os.environ.get("BBSENGINE6_DBNAME")
        or database_config.get("name")
    )
    if value is None or value == "":
        if required:
            raise ValueError("Set database.name in postoffice.json or POSTOFFICE_DATABASE")
        return None
    if not isinstance(value, str):
        raise ValueError("database.name must be a string")
    name = value.strip()
    if not name:
        if required:
            raise ValueError("database.name must not be empty")
        return None
    return name


def get_postoffice_admin_moniker(
    config: Optional[Dict[str, Any]] = None,
    *,
    required: bool = False,
) -> Optional[str]:
    """Return the Cyrus/Postoffice administrator moniker.

    ``POSTOFFICE_ADMIN_MONIKER`` overrides ``postoffice.admin_moniker``.
    This identity is for the Cyrus server ``admins:`` setting; it does not
    grant the BBS sysop role or bypass Postoffice application authorization.
    """
    env_value = os.environ.get("POSTOFFICE_ADMIN_MONIKER")
    section = get_postoffice_config(config)
    value = env_value if env_value is not None else section.get("admin_moniker")

    if value is None or value == "":
        if required:
            raise ValueError(
                "Set postoffice.admin_moniker or POSTOFFICE_ADMIN_MONIKER"
            )
        return None
    if not isinstance(value, str):
        raise ValueError("postoffice.admin_moniker must be a string")
    try:
        return _validate_admin_moniker(value)
    except ValueError:
        if required:
            raise
        return None


def get_postoffice_sasl_database_role(
    config: Optional[Dict[str, Any]] = None,
    *,
    required: bool = True,
) -> Optional[str]:
    """Return the PostgreSQL role Cyrus SASL SQL auxprop uses.

    `POSTOFFICE_SASL_DATABASE_ROLE` overrides the packaged
    `postoffice.sasl_database_role` value.
    """
    env_value = os.environ.get("POSTOFFICE_SASL_DATABASE_ROLE")
    if config is None:
        root = load_config(config_file=os.environ.get("POSTOFFICE_CONFIG_FILE"))
    else:
        root = config
    section = root.get("postoffice", {})
    value = env_value if env_value else section.get("sasl_database_role")

    if value is None or value == "":
        if required:
            raise ValueError(
                "Set postoffice.sasl_database_role or POSTOFFICE_SASL_DATABASE_ROLE"
            )
        return None
    if not isinstance(value, str):
        raise ValueError("postoffice.sasl_database_role must be a string")
    role = value.strip()
    if len(role) > 63 or not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(
            "postoffice.sasl_database_role must be a lowercase unquoted PostgreSQL identifier"
        )
    return role


def _validate_admin_moniker(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("postoffice.admin_moniker must be a string")
    moniker = value.strip()
    if not moniker:
        raise ValueError("postoffice.admin_moniker must not be empty")
    if any(char.isspace() or ord(char) < 32 or char in "#\"'" for char in moniker):
        raise ValueError(
            "postoffice.admin_moniker must be one Cyrus config token without whitespace or comment characters"
        )
    return moniker


def render_cyrus_admins_config(
    config_text: str,
    config: Optional[Dict[str, Any]] = None,
    *,
    admin_moniker: Optional[str] = None,
) -> str:
    """Render the active Cyrus ``admins:`` directive from Postoffice config."""
    moniker = (
        get_postoffice_admin_moniker(config, required=True)
        if admin_moniker is None
        else _validate_admin_moniker(admin_moniker)
    )
    moniker = _validate_admin_moniker(moniker)

    directive = re.compile(r"^[ \t]*admins[ \t]*:")
    rendered = []
    found = 0
    for line in config_text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body) :]
        match = directive.match(body)
        if match and not body.lstrip().startswith("#"):
            found += 1
            body = f"{match.group(0)} {moniker}"
        rendered.append(body + ending)
    if found != 1:
        raise ValueError(f"Expected exactly one active admins: directive; found {found}")
    return "".join(rendered)


def _parse_dsn(dsn: str) -> dict[str, str]:
    """Parse a DSN string into a dict."""
    params = {}
    for part in dsn.split():
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        params[key] = value
    return params


def _parse_accept_self_signed(params: dict[str, str]) -> bool:
    """Resolve the accept_self_signed flag from a parsed DSN dict.

    Accepts ``accept_self_signed=true|false`` (preferred) or
    ``insecure=true|false`` as a legacy alias. Defaults to ``False``; use a
    CA file or path to trust private Cyrus certificates.
    """
    raw = params.get("accept_self_signed", params.get("insecure", "false"))
    return str(raw).lower() == "true"


def _load_mailboxes_from_env() -> list:
    """Load mailbox configurations from environment variables.

    DSN format (comma-separated for multiple mailboxes):
        POSTOFFICE_MAILBOXES=host=imap.example.com user=admin password=secret,host=imap2.example.com user=u2 pass=p2

    Single mailbox shorthand:
        POSTOFFICE_MAILBOX=host=imap.example.com user=admin password=secret

    ``accept_self_signed`` (legacy alias: ``insecure``) defaults to
    ``false``. Prefer ``cafile``/``capath`` for private Cyrus CAs.
    """
    mailboxes = []

    dsn_list = os.environ.get("POSTOFFICE_MAILBOXES", "")
    if dsn_list:
        for dsn in dsn_list.split(","):
            dsn = dsn.strip()
            if dsn:
                params = _parse_dsn(dsn)
                mailboxes.append({
                    "host": params.get("host", ""),
                    "username": params.get("user", params.get("username", "")),
                    "password": params.get("password", params.get("pass", "")),
                    "mailbox": params.get("mailbox", "INBOX"),
                    "use_ssl": params.get("ssl", params.get("use_ssl", "true")).lower() == "true",
                    "port": int(params["port"]) if "port" in params else None,
                    "accept_self_signed": _parse_accept_self_signed(params),
                    "starttls": params.get("starttls", "true").lower() == "true",
                    "cafile": params.get("cafile"),
                    "capath": params.get("capath"),
                })

    single_dsn = os.environ.get("POSTOFFICE_MAILBOX", "")
    if single_dsn:
        params = _parse_dsn(single_dsn)
        mailboxes.append({
            "host": params.get("host", ""),
            "username": params.get("user", params.get("username", "")),
            "password": params.get("password", params.get("pass", "")),
            "mailbox": params.get("mailbox", "INBOX"),
            "use_ssl": params.get("ssl", params.get("use_ssl", "true")).lower() == "true",
            "port": int(params["port"]) if "port" in params else None,
            "accept_self_signed": _parse_accept_self_signed(params),
            "starttls": params.get("starttls", "true").lower() == "true",
            "cafile": params.get("cafile"),
            "capath": params.get("capath"),
        })

    return mailboxes


def load_config(
    config_file: Optional[str] = None,
    env_prefix: str = "POSTOFFICE_",
    **overrides: Any,
) -> Dict[str, Any]:
    """
    Load postoffice configuration with priority order:
        1. Command line / overrides (highest)
        2. Environment variables and mailboxes
        3. Explicit config_file (when provided)
        4. Bed deployment config/defaults
        5. postoffice.json package data (lowest)
    
    Environment variables:
        POSTOFFICE_<SECTION>_<KEY>=value or POSTOFFICE_<KEY>=value
        Examples: POSTOFFICE_ENABLED=true, POSTOFFICE_POLL_INTERVAL=60
    """
    config = load_postoffice_defaults()
    
    if config_file and os.path.exists(config_file):
        with open(config_file) as f:
            file_config = json.load(f)
            config = _merge_config(config, file_config)
    
    # Try deployment-specific Bed configuration if not provided explicitly.
    if not config_file:
        env_path = os.environ.get("BED_CONFIG")
        user_path = os.path.expanduser("~/.bbsengine6/bed.json")
        system_path = "/etc/bed/bed.json"
        
        for path in [env_path, user_path, system_path]:
            if path and Path(path).exists():
                with open(path) as f:
                    file_config = json.load(f)
                    config = _merge_bed_defaults(config, file_config)
                break
    
    # Merge env config into postoffice section
    env_config = _load_from_env(env_prefix)
    if env_config:
        if "postoffice" not in config:
            config["postoffice"] = {}
        config["postoffice"] = _merge_config(config["postoffice"], env_config)
    
    # Load mailboxes from environment
    mailboxes = _load_mailboxes_from_env()
    if mailboxes:
        if "postoffice" not in config:
            config["postoffice"] = {}
        existing = config["postoffice"].get("mailboxes")
        if isinstance(existing, list):
            config["postoffice"]["mailboxes"] = existing + mailboxes
        else:
            config["postoffice"]["mailboxes"] = mailboxes
    
    config = _merge_config(config, overrides)
    
    return config


def _load_from_env(prefix: str) -> Dict[str, Any]:
    """Load configuration from environment variables.
    
    Variable format: <PREFIX><KEY>=value
    Example: POSTOFFICE_ENABLED=true, POSTOFFICE_POLL_INTERVAL=60
    Results in: {"enabled": true, "poll_interval": 60}
    """
    config = {}
    for key, value in os.environ.items():
        if not key.startswith(prefix):
            continue
        
        config_key = key[len(prefix):]
        
        if value.lower() in ("true", "false"):
            config[config_key.lower()] = value.lower() == "true"
        elif value.isdigit():
            config[config_key.lower()] = int(value)
        else:
            config[config_key.lower()] = value
    
    return config


def _merge_config(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Deep merge override into base config."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge_config(result[key], value)
        else:
            result[key] = value
    return result


def reload_config() -> Dict[str, Any]:
    """Reload configuration from postoffice.json, ignoring any overrides."""
    return load_postoffice_defaults()


def load_explicit_config(
    env_prefix: str = "POSTOFFICE_",
    **overrides: Any,
) -> Dict[str, Any]:
    """
    Load postoffice configuration from explicit sources only:
    environment variables (POSTOFFICE_*), POSTOFFICE_MAILBOX(ES) DSNs,
    and keyword overrides. Unlike load_config(), this does NOT merge
    bed.json defaults, so an unset environment yields {"postoffice": {}}.
    """
    config: Dict[str, Any] = {}
    env_config = _load_from_env(env_prefix)
    if env_config:
        config["postoffice"] = env_config
    mailboxes = _load_mailboxes_from_env()
    if mailboxes:
        if "postoffice" not in config:
            config["postoffice"] = {}
        config["postoffice"]["mailboxes"] = mailboxes
    if overrides:
        config = _merge_config(config, overrides)
    return config
