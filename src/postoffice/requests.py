"""Typed front-end requests for Postoffice (bbsengine6 front-end seam)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from bbsengine6.seam.requests import Request


@dataclass(frozen=True)
class ListMailboxesRequest(Request):
    scope: str = "imap"
    moniker: Optional[str] = None


@dataclass(frozen=True)
class CheckMailRequest(Request):
    scope: str = "imap"
    moniker: Optional[str] = None


@dataclass(frozen=True)
class ListMessagesRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    limit: int = 200


@dataclass(frozen=True)
class ReadMessageRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    uid: int = 0
    max_bytes: int = 262144


@dataclass(frozen=True)
class ClaimMessageRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    uid: int = 0


@dataclass(frozen=True)
class UnclaimMessageRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    uid: int = 0


@dataclass(frozen=True)
class DeleteMessageRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    uid: int = 0


@dataclass(frozen=True)
class ReplyMessageRequest(Request):
    scope: str = "mailbox"
    moniker: Optional[str] = None
    mailbox_name: str = ""
    uid: int = 0
    body: str = ""
