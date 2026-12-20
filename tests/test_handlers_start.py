from __future__ import annotations

import httpx
import pytest
import respx
from maxapi import Bot, Dispatcher
from maxapi.enums.update import UpdateType
from maxapi.types import BotStarted, User

from app.api.client import PhotoschoolApiClient
from app.bot.handlers import WELCOME_TEXT, _handle_start, register_handlers
from app.bot.pending_store import PendingStore
from app.core.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        max_bot_token="x" * 20,
        bot_api_key="y" * 32,
        api_base_url="http://api.test",
        managers_chat_id=None,
        draft_ttl_hours=168,
        log_level="INFO",
    )


@pytest.fixture
async def api_client() -> PhotoschoolApiClient:
    client = PhotoschoolApiClient(base_url="http://api.test", api_key="y" * 32)
    await client.start()
    return client


@pytest.fixture
def bot(monkeypatch: pytest.MonkeyPatch) -> tuple[Bot, list[tuple[int, str]]]:
    instance = Bot(token="x" * 20)
    sent: list[tuple[int, str]] = []

    async def fake_send_message(*, chat_id: int, text: str) -> None:
        sent.append((chat_id, text))

    monkeypatch.setattr(instance, "send_message", fake_send_message)
    return instance, sent


class TestStartHandling:
    async def test_handle_start_upserts_user_and_sends_welcome(
        self,
        api_client: PhotoschoolApiClient,
        bot: tuple[Bot, list[tuple[int, str]]],
    ) -> None:
        bot_instance, sent = bot
        try:
            with respx.mock(assert_all_called=True) as router:
                route = router.post("http://api.test/api/users/max").mock(
                    return_value=httpx.Response(
                        200,
                        json={
                            "id": 1,
                            "max_id": 42,
                            "max_chat_id": 100,
                            "full_name": "Иван Иванов",
                        },
                    )
                )

                await _handle_start(
                    bot=bot_instance,
                    api=api_client,
                    chat_id=100,
                    user_id=42,
                    full_name="Иван Иванов",
                )
        finally:
            await api_client.close()

        assert route.called
        assert sent == [(100, WELCOME_TEXT)]

    async def test_handle_start_sends_welcome_even_if_upsert_fails(
        self,
        api_client: PhotoschoolApiClient,
        bot: tuple[Bot, list[tuple[int, str]]],
    ) -> None:
        bot_instance, sent = bot
        try:
            with respx.mock(assert_all_called=True) as router:
                router.post("http://api.test/api/users/max").mock(
                    return_value=httpx.Response(
                        500,
                        json={"error": {"code": "internal_error", "message": "boom"}},
                    )
                )

                await _handle_start(
                    bot=bot_instance,
                    api=api_client,
                    chat_id=100,
                    user_id=42,
                    full_name="Иван Иванов",
                )
        finally:
            await api_client.close()

        assert sent == [(100, WELCOME_TEXT)]

    async def test_bot_started_handler_is_registered(
        self,
        api_client: PhotoschoolApiClient,
        settings: Settings,
        bot: tuple[Bot, list[tuple[int, str]]],
    ) -> None:
        bot_instance, _ = bot
        dp = Dispatcher()
        try:
            register_handlers(
                dp,
                bot=bot_instance,
                api=api_client,
                settings=settings,
                pending=PendingStore(),
            )
            event = BotStarted(
                timestamp=1,
                chat_id=100,
                bot=bot_instance,
                user=User(
                    user_id=42,
                    first_name="Иван",
                    last_name="Иванов",
                    is_bot=False,
                    last_activity_time=1,
                ),
            )
            assert event.get_ids() == (100, 42)
            assert any(h.update_type == UpdateType.BOT_STARTED for h in dp.event_handlers)
        finally:
            await api_client.close()
