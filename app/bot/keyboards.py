from __future__ import annotations

from maxapi.types import (
    Attachment,
    AttachmentUpload,
    CallbackButton,
    InputMedia,
    InputMediaBuffer,
)
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder

from app.api.client import AgeGroupItem, BranchItem

type KeyboardAttachments = list[Attachment | InputMedia | InputMediaBuffer | AttachmentUpload]


def branches_keyboard(branches: list[BranchItem]) -> KeyboardAttachments:
    builder = InlineKeyboardBuilder()
    for branch in branches:
        builder.row(
            CallbackButton(
                text=f"{branch.name} ({branch.code})",
                payload=f"branch:{branch.id}",
            )
        )
    builder.row(CallbackButton(text="Отмена", payload="form:cancel"))
    return [builder.as_markup()]


def age_groups_keyboard(groups: list[AgeGroupItem]) -> KeyboardAttachments:
    builder = InlineKeyboardBuilder()
    for group in groups:
        builder.row(
            CallbackButton(
                text=f"{group.name} ({group.code})",
                payload=f"group:{group.id}",
            )
        )
    builder.row(CallbackButton(text="Отмена", payload="form:cancel"))
    return [builder.as_markup()]


def skip_keyboard(action: str) -> KeyboardAttachments:
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="Пропустить", payload=action),
        CallbackButton(text="Отмена", payload="form:cancel"),
    )
    return [builder.as_markup()]


def moderation_keyboard(draft_id: str) -> KeyboardAttachments:
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="Подтвердить", payload=f"mod:approve:{draft_id}"),
        CallbackButton(text="Отклонить", payload=f"mod:reject:{draft_id}"),
    )
    return [builder.as_markup()]


def duplicate_confirm_keyboard(draft_id: str) -> KeyboardAttachments:
    builder = InlineKeyboardBuilder()
    builder.row(
        CallbackButton(text="Отправить всё равно", payload=f"mod:force:{draft_id}"),
        CallbackButton(text="Отмена", payload=f"mod:cancel:{draft_id}"),
    )
    return [builder.as_markup()]
