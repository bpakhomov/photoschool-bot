# Photoschool MAX Bot

Лёгкий бот для мессенджера **MAX** на **Python 3.14 + `maxapi` + `httpx`**, работающий с REST API `photoschool` по ключу `X-API-Key`.

## Что умеет
- `/start` — регистрирует/обновляет пользователя в API (`POST /api/users/max`).
- `/apply` — пошаговая подача заявки (FSM): филиал → возрастная группа → имя ребёнка → возраст → имя родителя → телефон → дата пробного → комментарий.
- Отправляет черновик менеджеру на модерацию с кнопками **«Подтвердить» / «Отклонить»**.
- При `409 duplicate_application` показывает похожие заявки и кнопки **«Отправить всё равно» / «Отмена»**.
- `/link <код>` — привязка аккаунта менеджера по одноразовому коду из веб-панели.
- `/branches`, `/groups`, `/cancel`, `/help`.

## Переменные окружения и секреты (без `.env`)

Приоритет чтения: `<NAME>_FILE` → `/run/secrets/<secret_name>` → `<NAME>`.

| Переменная | Секрет (`/run/secrets/`) | Обязательна | По умолчанию | Описание |
|---|---|---|---|---|
| `MAX_BOT_TOKEN` | `max_bot_token` | да | — | Токен бота от MAX |
| `BOT_API_KEY` | `bot_api_key` | да (≥ 24 символов) | — | Тот же сервисный ключ, что и в `photoschool` |
| `API_BASE_URL` | — | нет | `http://localhost:8000` | Базовый URL бэкенда `photoschool` |
| `MANAGERS_CHAT_ID` | — | нет | `None` | ID общего чата менеджеров. Если не задан — рассылка в ЛС всем привязанным менеджерам из `GET /api/managers/max-recipients` |
| `DRAFT_TTL_HOURS` | — | нет | `168` | Сколько часов хранить черновики заявок в памяти (по умолчанию 168 = 1 неделя) |
| `LOG_LEVEL` | — | нет | `INFO` | Уровень логирования |

## Запуск локально
```bash
uv sync --dev
export MAX_BOT_TOKEN='your_max_bot_token'
export BOT_API_KEY='same_key_as_in_photoschool_api'
export API_BASE_URL='http://localhost:8000'
uv run python main.py
```

## Проверки
```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest -v
```
