from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date

from maxapi import Bot, Dispatcher, F
from maxapi.context import MemoryContext
from maxapi.types import BotStarted, Command, CommandStart, MessageCallback, MessageCreated, User

from app.api.client import (
    ApiError,
    ApplicationCreatePayload,
    DuplicateApplicationError,
    DuplicateCandidate,
    PhotoschoolApiClient,
)
from app.bot.keyboards import (
    age_groups_keyboard,
    branches_keyboard,
    duplicate_confirm_keyboard,
    moderation_keyboard,
    skip_keyboard,
)
from app.bot.pending_store import DraftStatus, PendingApplication, PendingStore
from app.bot.states import ApplicationForm
from app.core.config import Settings

logger = logging.getLogger(__name__)

WELCOME_TEXT = (
    "Добро пожаловать в ФотоШколу!\n"
    "Чтобы записать ребёнка на пробное занятие, отправьте /apply.\n"
    "Список всех команд: /help"
)

HELP_TEXT = (
    "Команды бота ФотоШколы:\n"
    "/apply — подать заявку на пробное занятие\n"
    "/branches — список филиалов\n"
    "/groups — список возрастных групп\n"
    "/link <код> — привязать аккаунт менеджера\n"
    "/cancel — отменить заполнение заявки\n"
    "/help — показать эту справку"
)


def register_handlers(
    dp: Dispatcher,
    *,
    bot: Bot,
    api: PhotoschoolApiClient,
    settings: Settings,
    pending: PendingStore,
) -> None:
    @dp.bot_started()
    async def on_bot_started(event: BotStarted) -> None:
        chat_id, user_id = event.get_ids()
        await _handle_start(
            bot=bot,
            api=api,
            chat_id=chat_id,
            user_id=user_id,
            full_name=event.user.full_name,
        )

    @dp.message_created(CommandStart())
    async def cmd_start(event: MessageCreated) -> None:
        chat_id, user_id = event.get_ids()
        if chat_id is None or user_id is None:
            return
        await _handle_start(
            bot=bot,
            api=api,
            chat_id=chat_id,
            user_id=user_id,
            full_name=_extract_full_name(event),
        )

    @dp.message_created(Command("help"))
    async def cmd_help(event: MessageCreated) -> None:
        await event.message.answer(HELP_TEXT)

    @dp.message_created(Command("cancel"))
    async def cmd_cancel(event: MessageCreated, context: MemoryContext) -> None:
        await context.clear()
        await event.message.answer("Заполнение заявки отменено. Чтобы начать заново: /apply")

    @dp.message_created(Command("branches"))
    async def cmd_branches(event: MessageCreated) -> None:
        try:
            branches = await api.list_branches(active_only=True)
        except ApiError as exc:
            await event.message.answer(f"Не удалось загрузить филиалы: {exc.message}")
            return
        if not branches:
            await event.message.answer("Активных филиалов пока нет.")
            return
        lines = [f"- {b.name} (код {b.code})" for b in branches]
        await event.message.answer("Филиалы ФотоШколы:\n" + "\n".join(lines))

    @dp.message_created(Command("groups"))
    async def cmd_groups(event: MessageCreated) -> None:
        try:
            groups = await api.list_age_groups(active_only=True)
        except ApiError as exc:
            await event.message.answer(f"Не удалось загрузить группы: {exc.message}")
            return
        if not groups:
            await event.message.answer("Активных возрастных групп пока нет.")
            return
        lines = [f"- {g.name} (код {g.code})" for g in groups]
        await event.message.answer("Возрастные группы:\n" + "\n".join(lines))

    @dp.message_created(Command("link"))
    async def cmd_link(event: MessageCreated) -> None:
        chat_id, user_id = event.get_ids()
        if chat_id is None or user_id is None:
            return
        text = (event.message.body.text or "").strip() if event.message.body else ""
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await event.message.answer("Использование: /link <одноразовый_код>")
            return
        code = parts[1].strip()
        try:
            await api.link_max_account(code=code, max_id=user_id, max_chat_id=chat_id)
        except ApiError as exc:
            await event.message.answer(f"Не удалось привязать аккаунт: {exc.message}")
            return
        await event.message.answer("Аккаунт менеджера успешно привязан!")

    @dp.message_created(Command("apply"))
    async def cmd_apply(event: MessageCreated, context: MemoryContext) -> None:
        try:
            branches = await api.list_branches(active_only=True)
        except ApiError as exc:
            await event.message.answer(f"Ошибка загрузки филиалов: {exc.message}")
            return
        if not branches:
            await event.message.answer("Сейчас нет активных филиалов для записи.")
            return
        await context.clear()
        await context.set_state(ApplicationForm.branch)
        await event.message.answer(
            "Шаг 1/8. Выберите филиал:",
            attachments=branches_keyboard(branches),
        )

    @dp.message_callback(F.callback.payload == "form:cancel")
    async def cb_form_cancel(event: MessageCallback, context: MemoryContext) -> None:
        await context.clear()
        await event.answer(
            notification="Отменено",
            new_text="Заполнение заявки отменено.",
            attachments=[],
        )

    @dp.message_callback(F.callback.payload.startswith("branch:"))
    async def cb_branch(event: MessageCallback, context: MemoryContext) -> None:
        payload = event.callback.payload or ""
        branch_id = _parse_int_suffix(payload, "branch:")
        if branch_id is None:
            await event.answer(notification="Некорректный филиал")
            return
        try:
            branches = await api.list_branches(active_only=True)
            groups = await api.list_age_groups(active_only=True)
        except ApiError as exc:
            await event.answer(notification=f"Ошибка API: {exc.message}")
            return
        branch = next((b for b in branches if b.id == branch_id), None)
        if branch is None:
            await event.answer(notification="Филиал не найден")
            return
        if not groups:
            await event.answer(
                notification="Нет групп",
                new_text="Сейчас нет активных возрастных групп.",
                attachments=[],
            )
            await context.clear()
            return
        await context.update_data(branch_id=branch.id, branch_name=branch.name)
        await context.set_state(ApplicationForm.age_group)
        await event.answer(
            new_text=f"Филиал: {branch.name}\n\nШаг 2/8. Выберите возрастную группу:",
            attachments=age_groups_keyboard(groups),
        )

    @dp.message_callback(F.callback.payload.startswith("group:"))
    async def cb_group(event: MessageCallback, context: MemoryContext) -> None:
        payload = event.callback.payload or ""
        group_id = _parse_int_suffix(payload, "group:")
        if group_id is None:
            await event.answer(notification="Некорректная группа")
            return
        try:
            groups = await api.list_age_groups(active_only=True)
        except ApiError as exc:
            await event.answer(notification=f"Ошибка API: {exc.message}")
            return
        group = next((g for g in groups if g.id == group_id), None)
        if group is None:
            await event.answer(notification="Группа не найдена")
            return
        await context.update_data(age_group_id=group.id, age_group_name=group.name)
        await context.set_state(ApplicationForm.child_name)
        await event.answer(
            new_text=f"Группа: {group.name}\n\nШаг 3/8. Введите ФИО или имя ребёнка:",
            attachments=[],
        )

    @dp.message_created(ApplicationForm.child_name)
    async def step_child_name(event: MessageCreated, context: MemoryContext) -> None:
        text = _message_text(event)
        if not text:
            await event.message.answer("Введите имя ребёнка текстом:")
            return
        await context.update_data(child_name=text)
        await context.set_state(ApplicationForm.child_age)
        await event.message.answer("Шаг 4/8. Введите возраст ребёнка (число от 1 до 99):")

    @dp.message_created(ApplicationForm.child_age)
    async def step_child_age(event: MessageCreated, context: MemoryContext) -> None:
        text = _message_text(event)
        try:
            age = int(text)
        except ValueError:
            age = -1
        if age < 1 or age > 99:
            await event.message.answer("Возраст должен быть числом от 1 до 99. Попробуйте ещё раз:")
            return
        await context.update_data(child_age=age)
        await context.set_state(ApplicationForm.parent_name)
        await event.message.answer("Шаг 5/8. Введите имя родителя:")

    @dp.message_created(ApplicationForm.parent_name)
    async def step_parent_name(event: MessageCreated, context: MemoryContext) -> None:
        text = _message_text(event)
        if not text:
            await event.message.answer("Введите имя родителя текстом:")
            return
        await context.update_data(parent_name=text)
        await context.set_state(ApplicationForm.parent_phone)
        await event.message.answer("Шаг 6/8. Введите телефон родителя (например, 89001112233):")

    @dp.message_created(ApplicationForm.parent_phone)
    async def step_parent_phone(event: MessageCreated, context: MemoryContext) -> None:
        text = _message_text(event)
        digits = "".join(ch for ch in text if ch.isdigit())
        if len(digits) < 10:
            await event.message.answer("Похоже, номер слишком короткий. Введите телефон ещё раз:")
            return
        await context.update_data(parent_phone=text)
        await context.set_state(ApplicationForm.trial_date)
        await event.message.answer(
            "Шаг 7/8. Введите желаемую дату пробного занятия (ГГГГ-ММ-ДД)\n"
            "или нажмите «Пропустить»:",
            attachments=skip_keyboard("skip:trial_date"),
        )

    @dp.message_callback(F.callback.payload == "skip:trial_date")
    async def cb_skip_trial_date(event: MessageCallback, context: MemoryContext) -> None:
        await context.update_data(trial_date=None)
        await context.set_state(ApplicationForm.comment)
        await event.answer(
            new_text="Шаг 8/8. Добавьте комментарий (или нажмите «Пропустить»):",
            attachments=skip_keyboard("skip:comment"),
        )

    @dp.message_created(ApplicationForm.trial_date)
    async def step_trial_date(event: MessageCreated, context: MemoryContext) -> None:
        text = _message_text(event)
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            await event.message.answer("Неверный формат даты. Введите ГГГГ-ММ-ДД (или пропустите):")
            return
        await context.update_data(trial_date=parsed.isoformat())
        await context.set_state(ApplicationForm.comment)
        await event.message.answer(
            "Шаг 8/8. Добавьте комментарий (или нажмите «Пропустить»):",
            attachments=skip_keyboard("skip:comment"),
        )

    @dp.message_callback(F.callback.payload == "skip:comment")
    async def cb_skip_comment(event: MessageCallback, context: MemoryContext) -> None:
        chat_id, user_id = event.get_ids()
        data = await context.get_data()
        await context.clear()
        if user_id is None:
            await event.answer(notification="Не удалось определить пользователя")
            return
        full_name = event.from_user.full_name if isinstance(event.from_user, User) else None
        await _finalize_draft(
            data=data,
            comment="",
            applicant_max_id=user_id,
            applicant_max_chat_id=chat_id,
            applicant_full_name=full_name,
            bot=bot,
            api=api,
            settings=settings,
            pending=pending,
        )
        await event.answer(
            new_text="Заявка отправлена менеджеру на подтверждение. Мы сообщим о решении!",
            attachments=[],
        )

    @dp.message_created(ApplicationForm.comment)
    async def step_comment(event: MessageCreated, context: MemoryContext) -> None:
        chat_id, user_id = event.get_ids()
        comment = _message_text(event)
        data = await context.get_data()
        await context.clear()
        if user_id is None:
            return
        full_name = _extract_full_name(event)
        await _finalize_draft(
            data=data,
            comment=comment,
            applicant_max_id=user_id,
            applicant_max_chat_id=chat_id,
            applicant_full_name=full_name,
            bot=bot,
            api=api,
            settings=settings,
            pending=pending,
        )
        await event.message.answer(
            "Заявка отправлена менеджеру на подтверждение. Мы сообщим о решении!"
        )

    @dp.message_callback(F.callback.payload.startswith("mod:"))
    async def cb_moderation(event: MessageCallback) -> None:
        payload = event.callback.payload or ""
        parts = payload.split(":", 2)
        if len(parts) != 3:
            await event.answer(notification="Некорректное действие")
            return
        _, action, draft_id = parts
        draft = pending.get(draft_id)
        if draft is None:
            await event.answer(notification="Черновик заявки не найден")
            return
        if draft.status != DraftStatus.PENDING:
            await event.answer(notification="Заявка уже обработана", attachments=[])
            return

        _, manager_max_id = event.get_ids()
        if manager_max_id is None:
            await event.answer(notification="Не удалось определить менеджера")
            return

        if action == "reject":
            if not await _is_authorized_manager(api, manager_max_id):
                await event.answer(notification="Недостаточно прав менеджера")
                return
            pending.mark_status(
                draft_id,
                status=DraftStatus.REJECTED,
                handled_by_max_id=manager_max_id,
            )
            await event.answer(
                notification="Заявка отклонена",
                new_text=f"{_format_draft(draft)}\n\nСтатус: ОТКЛОНЕНА",
                attachments=[],
            )
            await _notify_applicant(
                bot,
                draft,
                "К сожалению, ваша заявка была отклонена. Свяжитесь с нами для уточнения.",
            )
            return

        if action == "cancel":
            if not await _is_authorized_manager(api, manager_max_id):
                await event.answer(notification="Недостаточно прав менеджера")
                return
            pending.mark_status(
                draft_id,
                status=DraftStatus.CANCELLED,
                handled_by_max_id=manager_max_id,
            )
            await event.answer(
                notification="Отменено",
                new_text=f"{_format_draft(draft)}\n\nСтатус: ОТМЕНЕНА (дубликат)",
                attachments=[],
            )
            return

        if action in {"approve", "force"}:
            allow_duplicate = action == "force"
            save_payload = replace(draft.payload, allow_duplicate=allow_duplicate)
            try:
                created = await api.create_application(
                    save_payload,
                    manager_max_id=manager_max_id,
                )
            except DuplicateApplicationError as exc:
                text = (
                    f"{_format_draft(draft)}\n\n"
                    f"Найдены похожие активные заявки:\n{_format_duplicates(exc.candidates)}"
                )
                await event.answer(
                    notification="Найдены дубликаты",
                    new_text=text,
                    attachments=duplicate_confirm_keyboard(draft_id),
                )
                return
            except ApiError as exc:
                await event.answer(notification=f"Ошибка: {exc.message}")
                return

            pending.mark_status(
                draft_id,
                status=DraftStatus.APPROVED,
                handled_by_max_id=manager_max_id,
            )
            await event.answer(
                notification=f"Сохранено #{created.id}",
                new_text=(
                    f"{_format_draft(draft)}\n\n"
                    f"Статус: ПОДТВЕРЖДЕНА (#{created.id}, код {created.age_group})"
                ),
                attachments=[],
            )
            await _notify_applicant(
                bot,
                draft,
                f"Ваша заявка #{created.id} подтверждена! Ждём вас в ФотоШколе.",
            )


async def _finalize_draft(
    *,
    data: dict[str, object],
    comment: str,
    applicant_max_id: int,
    applicant_max_chat_id: int | None,
    applicant_full_name: str | None,
    bot: Bot,
    api: PhotoschoolApiClient,
    settings: Settings,
    pending: PendingStore,
) -> None:
    raw_trial = data.get("trial_date")
    trial_date = date.fromisoformat(raw_trial) if isinstance(raw_trial, str) and raw_trial else None
    payload = ApplicationCreatePayload(
        branch_id=int(str(data["branch_id"])),
        age_group_id=int(str(data["age_group_id"])),
        child_name=str(data["child_name"]),
        child_age=int(str(data["child_age"])),
        parent_name=str(data["parent_name"]),
        parent_phone=str(data["parent_phone"]),
        trial_date=trial_date,
        comment=comment,
        applicant_max_id=applicant_max_id,
        applicant_max_chat_id=applicant_max_chat_id,
        applicant_full_name=applicant_full_name,
    )
    draft = pending.add(
        payload=payload,
        branch_name=str(data.get("branch_name", "")),
        age_group_name=str(data.get("age_group_name", "")),
    )

    chat_ids = await _resolve_manager_chats(api, settings)
    if not chat_ids:
        logger.warning("No manager chats available to deliver draft %s", draft.draft_id)
        return

    text = _format_draft(draft)
    markup = moderation_keyboard(draft.draft_id)
    for target_chat_id in chat_ids:
        try:
            await bot.send_message(
                chat_id=target_chat_id,
                text=text,
                attachments=markup,
            )
        except Exception as exc:
            logger.exception(
                "Failed to send draft %s to chat %s: %s", draft.draft_id, target_chat_id, exc
            )


async def _is_authorized_manager(api: PhotoschoolApiClient, max_user_id: int) -> bool:
    try:
        recipients = await api.list_max_recipients()
    except ApiError as exc:
        logger.warning("Failed to verify manager %s: %s", max_user_id, exc)
        return False
    return any(item.max_id == max_user_id for item in recipients)


async def _resolve_manager_chats(api: PhotoschoolApiClient, settings: Settings) -> list[int]:
    if settings.managers_chat_id is not None:
        return [settings.managers_chat_id]
    try:
        recipients = await api.list_max_recipients()
    except ApiError as exc:
        logger.warning("Failed to fetch max recipients: %s", exc)
        return []
    return [item.max_chat_id for item in recipients]


async def _notify_applicant(bot: Bot, draft: PendingApplication, text: str) -> None:
    if draft.payload.applicant_max_chat_id is None:
        return
    try:
        await bot.send_message(chat_id=draft.payload.applicant_max_chat_id, text=text)
    except Exception as exc:
        logger.warning("Failed to notify applicant %s: %s", draft.payload.applicant_max_id, exc)


async def _handle_start(
    *,
    bot: Bot,
    api: PhotoschoolApiClient,
    chat_id: int,
    user_id: int,
    full_name: str | None,
) -> None:
    try:
        await api.upsert_max_user(
            max_id=user_id,
            max_chat_id=chat_id,
            full_name=full_name,
        )
    except ApiError as exc:
        logger.warning("Failed to upsert MAX user %s: %s", user_id, exc)

    await bot.send_message(chat_id=chat_id, text=WELCOME_TEXT)


def _format_draft(draft: PendingApplication) -> str:
    p = draft.payload
    trial = p.trial_date.isoformat() if p.trial_date else "не указана"
    comment = p.comment or "—"
    return (
        f"Новая заявка (черновик {draft.draft_id}):\n"
        f"Филиал: {draft.branch_name}\n"
        f"Группа: {draft.age_group_name}\n"
        f"Ребёнок: {p.child_name}, {p.child_age} лет\n"
        f"Родитель: {p.parent_name}\n"
        f"Телефон: {p.parent_phone}\n"
        f"Дата пробного: {trial}\n"
        f"Комментарий: {comment}"
    )


def _format_duplicates(candidates: list[DuplicateCandidate]) -> str:
    lines: list[str] = []
    for item in candidates:
        trial = f", пробное {item.trial_date}" if item.trial_date else ""
        lines.append(f"- #{item.id}: {item.child_name} ({item.status}{trial})")
    return "\n".join(lines)


def _message_text(event: MessageCreated) -> str:
    if event.message.body is None or event.message.body.text is None:
        return ""
    return event.message.body.text.strip()


def _extract_full_name(event: MessageCreated) -> str | None:
    if isinstance(event.from_user, User):
        return event.from_user.full_name
    return None


def _parse_int_suffix(payload: str, prefix: str) -> int | None:
    raw = payload.removeprefix(prefix).strip()
    try:
        return int(raw)
    except ValueError:
        return None
