from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from app.api.client import ApplicationCreatePayload

DEFAULT_DRAFT_TTL = timedelta(hours=24)


class DraftStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class PendingApplication:
    draft_id: str
    payload: ApplicationCreatePayload
    branch_name: str
    age_group_name: str
    status: DraftStatus = DraftStatus.PENDING
    handled_by_max_id: int | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class PendingStore:
    def __init__(self, *, ttl: timedelta = DEFAULT_DRAFT_TTL) -> None:
        self._items: dict[str, PendingApplication] = {}
        self._ttl = ttl

    def add(
        self,
        *,
        payload: ApplicationCreatePayload,
        branch_name: str,
        age_group_name: str,
    ) -> PendingApplication:
        self.evict_expired()
        draft_id = secrets.token_hex(6)
        draft = PendingApplication(
            draft_id=draft_id,
            payload=payload,
            branch_name=branch_name,
            age_group_name=age_group_name,
        )
        self._items[draft_id] = draft
        return draft

    def get(self, draft_id: str) -> PendingApplication | None:
        self.evict_expired()
        return self._items.get(draft_id)

    def mark_status(
        self,
        draft_id: str,
        *,
        status: DraftStatus,
        handled_by_max_id: int,
    ) -> bool:
        draft = self._items.get(draft_id)
        if draft is None or draft.status != DraftStatus.PENDING:
            return False
        draft.status = status
        draft.handled_by_max_id = handled_by_max_id
        return True

    def evict_expired(self, *, now: datetime | None = None) -> int:
        current = now or datetime.now(UTC)
        cutoff = current - self._ttl
        expired_ids = [
            draft_id for draft_id, draft in self._items.items() if draft.created_at < cutoff
        ]
        for draft_id in expired_ids:
            del self._items[draft_id]
        return len(expired_ids)
