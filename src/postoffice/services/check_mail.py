# postoffice/services/check_mail.py
# On-demand mail check: count UNSEEN across all configured mailboxes.

import asyncio
from typing import Any, Dict, List, Optional

from bbsengine6 import io

from .config import MailboxConfig, load_mailboxes
from . import postoffice_client as svc_imap


async def check_mail(
    config: Optional[Dict[str, Any]] = None, moniker: str = ""
) -> Dict[str, Any]:
    """On-demand mail check.

    Iterates configured mailboxes and returns a result dict:
        {
            "success": bool,
            "mailboxes_checked": int,
            "total_unread": int,
            "errors": [str, ...],
        }
    """
    if config is None:
        from ..config import get_postoffice_config, load_config

        config = get_postoffice_config(load_config())
    mailboxes: List[MailboxConfig] = load_mailboxes(config)
    result: Dict[str, Any] = {
        "success": False,
        "mailboxes_checked": 0,
        "total_unread": 0,
        "errors": [],
    }
    for mb in mailboxes:
        result["mailboxes_checked"] += 1
        try:
            count = await asyncio.get_event_loop().run_in_executor(
                None, svc_imap.count_unseen, mb
            )
            result["total_unread"] += count
        except Exception as e:
            result["errors"].append(f"{mb.host}: {e}")
            io.echo(f"check_mail[{mb.host}]: {e}", level="error")
    result["success"] = result["mailboxes_checked"] > 0 and not result["errors"]
    if not mailboxes:
        result["errors"].append("No IMAP mailboxes are configured")
    return result
