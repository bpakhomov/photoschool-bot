from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.api.client import ApplicationCreatePayload
from app.bot.pending_store import DraftStatus, PendingStore


def _sample_payload() -> ApplicationCreatePayload:
    return ApplicationCreatePayload(
        branch_id=1,
        age_group_id=1,
        child_name="Иван",
        child_age=10,
        parent_name="Мария",
        parent_phone="89991112233",
        trial_date=None,
        comment="",
        applicant_max_id=100,
        applicant_max_chat_id=200,
        applicant_full_name="Мария",
    )


def test_pending_store_prevents_double_handling() -> None:
    store = PendingStore()
    draft = store.add(payload=_sample_payload(), branch_name="Некст", age_group_name="Средняя")
    assert draft.status == DraftStatus.PENDING

    assert store.mark_status(draft.draft_id, status=DraftStatus.APPROVED, handled_by_max_id=1)
    assert not store.mark_status(draft.draft_id, status=DraftStatus.REJECTED, handled_by_max_id=2)
    stored = store.get(draft.draft_id)
    assert stored is not None
    assert stored.status == DraftStatus.APPROVED
    assert stored.handled_by_max_id == 1


def test_pending_store_evicts_expired_drafts() -> None:
    store = PendingStore(ttl=timedelta(hours=1))
    draft = store.add(payload=_sample_payload(), branch_name="Некст", age_group_name="Средняя")
    removed = store.evict_expired(now=datetime.now(UTC) + timedelta(hours=2))
    assert removed == 1
    assert store.get(draft.draft_id) is None
