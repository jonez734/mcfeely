# postoffice/services/mailbox_poller.py
# Background poller: runs an asyncio task that periodically checks each
# configured mailbox for new mail and fires notifications.

import asyncio
import logging
from typing import Any, Dict, List, Optional

from .config import MailboxConfig, load_mailboxes
from . import postoffice_client as svc_imap
from . import message

logger = logging.getLogger(__name__)


class MailboxPoller:
    """Async background poller for one or more mailboxes."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self._enabled: bool = self.config.get("enabled", False)
        self._poll_interval: int = self.config.get("poll_interval", 30)
        self._mailboxes: List[MailboxConfig] = load_mailboxes(self.config)
        self._task: Optional[asyncio.Task] = None
        self._running: bool = False

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    @property
    def poll_interval(self) -> int:
        return self._poll_interval

    @property
    def mailboxes(self) -> List[MailboxConfig]:
        return list(self._mailboxes)

    def start(self) -> bool:
        """Start polling in the active event loop; return whether it started."""
        if not self._enabled:
            logger.info("MailboxPoller: disabled, not starting")
            return False
        if self._running:
            logger.warning("MailboxPoller: already running")
            return True

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.error("MailboxPoller.start: requires a running asyncio event loop")
            return False
        self._running = True
        self._task = loop.create_task(self._poll_loop())
        logger.info(
            f"MailboxPoller: started (interval={self._poll_interval}s, "
            f"mailboxes={len(self._mailboxes)})"
        )
        return True

    def stop(self) -> None:
        """Stop the background polling task."""
        if not self._running:
            return
        self._running = False
        if self._task is not None:
            self._task.cancel()
            self._task = None
        logger.info("MailboxPoller: stopped")

    async def _poll_loop(self) -> None:
        """Main loop: poll all mailboxes, then sleep."""
        while self._running:
            try:
                await self._poll_all_mailboxes()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"MailboxPoller._poll_loop: {e}")
            try:
                await asyncio.sleep(self._poll_interval)
            except asyncio.CancelledError:
                break

    async def _poll_all_mailboxes(self) -> None:
        """Poll each configured mailbox once."""
        for mb in self._mailboxes:
            try:
                await self._check_mailbox(mb)
            except Exception as e:
                logger.error(f"MailboxPoller._poll_all_mailboxes[{mb.host}]: {e}")

    async def _check_mailbox(self, mb: MailboxConfig) -> None:
        """Check a single mailbox: connect, fetch envelopes, notify."""
        try:
            await asyncio.get_event_loop().run_in_executor(
                None, self._check_mailbox_sync, mb
            )
        except Exception as e:
            logger.error(f"MailboxPoller._check_mailbox[{mb.host}]: {e}")

    def _check_mailbox_sync(self, mb: MailboxConfig) -> None:
        """Synchronous IMAP check (runs in executor)."""
        conn = None
        try:
            if not mb.recipients:
                logger.debug("MailboxPoller: notifications disabled for %s", mb.mailbox)
                return
            conn = svc_imap.connect(mb, readonly=False)
            envelopes, message_ids = svc_imap.fetch_envelopes(conn, limit=5)
            if envelopes:
                sent = message.notify_new_messages(
                    envelopes,
                    recipients=mb.recipients,
                    to=f"{mb.username}@{mb.host}/{mb.mailbox}",
                )
                if sent != len(envelopes):
                    logger.warning(
                        "MailboxPoller: only %d/%d notifications persisted for %s; "
                        "leaving messages unseen for retry",
                        sent,
                        len(envelopes),
                        mb.mailbox,
                    )
                    return
                for msg_id in message_ids:
                    try:
                        if isinstance(msg_id, bytes):
                            msg_id = msg_id.decode("ascii", errors="replace")
                        elif isinstance(msg_id, int):
                            msg_id = str(msg_id)
                        status, response = conn.uid(
                            "STORE", msg_id, "+FLAGS.SILENT", "(\\Seen)"
                        )
                        if status != "OK":
                            logger.warning(
                                "MailboxPoller: could not acknowledge UID %s: %r",
                                msg_id,
                                response,
                            )
                    except Exception as e:
                        logger.warning(
                            "MailboxPoller: could not acknowledge UID %r: %s",
                            msg_id,
                            e,
                        )
        except Exception as e:
            logger.error(f"MailboxPoller._check_mailbox_sync[{mb.host}]: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                try:
                    conn.logout()
                except Exception:
                    pass
