from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import httpx
from pydantic import BaseModel


class ApiError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        error_code: str | None = None,
        details: object = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details


class DuplicateApplicationError(ApiError):
    def __init__(self, message: str, candidates: list[DuplicateCandidate]) -> None:
        super().__init__(
            message,
            status_code=409,
            error_code="duplicate_application",
            details=candidates,
        )
        self.candidates = candidates


class BranchItem(BaseModel):
    id: int
    code: str
    name: str
    sheet_name: str
    address: str | None = None
    is_active: bool = True


class AgeGroupItem(BaseModel):
    id: int
    code: str
    name: str
    min_age: int | None = None
    max_age: int | None = None
    is_active: bool = True


class MaxRecipient(BaseModel):
    id: int
    full_name: str | None = None
    role: str
    max_id: int
    max_chat_id: int


class DuplicateCandidate(BaseModel):
    id: int
    child_name: str
    parent_phone: str
    branch_name: str
    status: str
    trial_date: str | None = None
    created_at: str


class ApplicationCreated(BaseModel):
    id: int
    branch_name: str
    age_group_name: str
    age_group: str
    child_name: str
    status: str


@dataclass(frozen=True, slots=True)
class ApplicationCreatePayload:
    branch_id: int
    age_group_id: int
    child_name: str
    child_age: int
    parent_name: str
    parent_phone: str
    trial_date: date | None
    comment: str
    applicant_max_id: int
    applicant_max_chat_id: int | None
    applicant_full_name: str | None
    allow_duplicate: bool = False


class PhotoschoolApiClient:
    def __init__(self, *, base_url: str, api_key: str, timeout: float = 10.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = httpx.Timeout(timeout)
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={"X-API-Key": self._api_key},
            timeout=self._timeout,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def upsert_max_user(
        self,
        *,
        max_id: int,
        max_chat_id: int,
        full_name: str | None = None,
    ) -> dict[str, object]:
        response = await self._request(
            "POST",
            "/api/users/max",
            json_body={
                "max_id": max_id,
                "max_chat_id": max_chat_id,
                "full_name": full_name,
            },
        )
        return _as_dict(response.json())

    async def link_max_account(
        self,
        *,
        code: str,
        max_id: int,
        max_chat_id: int,
    ) -> dict[str, object]:
        response = await self._request(
            "POST",
            "/api/managers/link-max",
            json_body={
                "code": code,
                "max_id": max_id,
                "max_chat_id": max_chat_id,
            },
        )
        return _as_dict(response.json())

    async def list_max_recipients(self) -> list[MaxRecipient]:
        response = await self._request("GET", "/api/managers/max-recipients")
        raw = response.json()
        if not isinstance(raw, list):
            return []
        return [MaxRecipient.model_validate(item) for item in raw]

    async def list_branches(self, *, active_only: bool = True) -> list[BranchItem]:
        response = await self._request(
            "GET",
            "/api/branches",
            params={"active_only": "true" if active_only else "false"},
        )
        raw = response.json()
        if not isinstance(raw, list):
            return []
        return [BranchItem.model_validate(item) for item in raw]

    async def list_age_groups(self, *, active_only: bool = True) -> list[AgeGroupItem]:
        response = await self._request(
            "GET",
            "/api/age-groups",
            params={"active_only": "true" if active_only else "false"},
        )
        raw = response.json()
        if not isinstance(raw, list):
            return []
        return [AgeGroupItem.model_validate(item) for item in raw]

    async def create_application(
        self,
        payload: ApplicationCreatePayload,
        *,
        manager_max_id: int,
    ) -> ApplicationCreated:
        body: dict[str, object] = {
            "branch_id": payload.branch_id,
            "age_group_id": payload.age_group_id,
            "child_name": payload.child_name,
            "child_age": payload.child_age,
            "parent_name": payload.parent_name,
            "parent_phone": payload.parent_phone,
            "trial_date": payload.trial_date.isoformat() if payload.trial_date else None,
            "comment": payload.comment,
            "applicant_max_id": payload.applicant_max_id,
            "applicant_max_chat_id": payload.applicant_max_chat_id,
            "applicant_full_name": payload.applicant_full_name,
            "allow_duplicate": payload.allow_duplicate,
        }
        response = await self._request(
            "POST",
            "/api/applications",
            headers={"X-Max-User-Id": str(manager_max_id)},
            json_body=body,
        )
        return ApplicationCreated.model_validate(response.json())

    async def _request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> httpx.Response:
        if self._client is None:
            raise RuntimeError("PhotoschoolApiClient has not been started")
        try:
            response = await self._client.request(
                method,
                path,
                headers=headers,
                params=params,
                json=json_body,
            )
        except httpx.HTTPError as exc:
            raise ApiError(f"API network error: {exc}", status_code=503) from exc

        if response.status_code >= 400:
            _raise_for_api_error(response)
        return response


def _raise_for_api_error(response: httpx.Response) -> None:
    message = f"HTTP {response.status_code}"
    error_code: str | None = None
    details: object = None
    try:
        parsed = response.json()
    except ValueError:
        parsed = None

    if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
        inner = parsed["error"]
        raw_msg = inner.get("message")
        raw_code = inner.get("code")
        details = inner.get("details")
        if isinstance(raw_msg, str) and raw_msg:
            message = raw_msg
        if isinstance(raw_code, str) and raw_code:
            error_code = raw_code

    if (
        response.status_code == 409
        and error_code == "duplicate_application"
        and isinstance(details, list)
    ):
        candidates = [DuplicateCandidate.model_validate(item) for item in details]
        raise DuplicateApplicationError(message, candidates)

    raise ApiError(
        message,
        status_code=response.status_code,
        error_code=error_code,
        details=details,
    )


def _as_dict(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    return {}
