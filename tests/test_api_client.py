from __future__ import annotations

import json

import httpx
import pytest
import respx

from app.api.client import (
    ApplicationCreatePayload,
    DuplicateApplicationError,
    PhotoschoolApiClient,
)


@pytest.fixture
async def api_client() -> PhotoschoolApiClient:
    client = PhotoschoolApiClient(base_url="http://api.test", api_key="x" * 32)
    await client.start()
    return client


class TestPhotoschoolApiClient:
    async def test_list_branches_and_age_groups(self, api_client: PhotoschoolApiClient) -> None:
        try:
            with respx.mock(assert_all_called=True) as router:
                router.get("http://api.test/api/branches").mock(
                    return_value=httpx.Response(
                        200,
                        json=[
                            {
                                "id": 1,
                                "code": "2",
                                "name": "Некст",
                                "sheet_name": "Дзерж",
                                "is_active": True,
                            }
                        ],
                    )
                )
                router.get("http://api.test/api/age-groups").mock(
                    return_value=httpx.Response(
                        200,
                        json=[
                            {
                                "id": 1,
                                "code": "2",
                                "name": "Средняя",
                                "min_age": 7,
                                "max_age": 12,
                                "is_active": True,
                            }
                        ],
                    )
                )

                branches = await api_client.list_branches(active_only=True)
                groups = await api_client.list_age_groups(active_only=True)

            assert len(branches) == 1
            assert branches[0].code == "2"
            assert len(groups) == 1
            assert groups[0].code == "2"
        finally:
            await api_client.close()

    async def test_create_application_duplicate_raises_typed_error(
        self,
        api_client: PhotoschoolApiClient,
    ) -> None:
        payload = ApplicationCreatePayload(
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
        try:
            with respx.mock(assert_all_called=True) as router:
                route = router.post("http://api.test/api/applications").mock(
                    return_value=httpx.Response(
                        409,
                        json={
                            "error": {
                                "code": "duplicate_application",
                                "message": "Found similar active applications",
                                "details": [
                                    {
                                        "id": 42,
                                        "child_name": "Иван",
                                        "parent_phone": "89991112233",
                                        "branch_name": "Некст",
                                        "status": "confirmed",
                                        "trial_date": None,
                                        "created_at": "2026-12-20T10:00:00+00:00",
                                    }
                                ],
                            }
                        },
                    )
                )

                with pytest.raises(DuplicateApplicationError) as exc_info:
                    await api_client.create_application(payload, manager_max_id=777)

            assert exc_info.value.candidates[0].id == 42
            req = route.calls.last.request
            assert req.headers["X-API-Key"] == "x" * 32
            assert req.headers["X-Max-User-Id"] == "777"
            sent = json.loads(req.content)
            assert sent["allow_duplicate"] is False
        finally:
            await api_client.close()
