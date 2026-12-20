from __future__ import annotations

import asyncio
from datetime import timedelta

from maxapi import Bot, Dispatcher

from app.api.client import PhotoschoolApiClient
from app.bot.handlers import register_handlers
from app.bot.pending_store import PendingStore
from app.core.config import Settings
from app.core.logging import configure_logging


async def run() -> None:
    settings = Settings.from_env()
    configure_logging(settings.log_level)

    api = PhotoschoolApiClient(
        base_url=settings.api_base_url,
        api_key=settings.bot_api_key,
    )
    await api.start()

    bot = Bot(settings.max_bot_token)
    dp = Dispatcher()
    pending = PendingStore(ttl=timedelta(hours=settings.draft_ttl_hours))
    register_handlers(dp, bot=bot, api=api, settings=settings, pending=pending)

    try:
        await dp.start_polling(bot)
    finally:
        await api.close()


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
