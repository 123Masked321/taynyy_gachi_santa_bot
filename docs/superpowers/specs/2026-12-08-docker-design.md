# Docker — дизайн

## Зачем
Поднимать бота вместе с базой одной командой (`docker compose up -d`), без ручной установки Python/Postgres — например, на VPS.

## Цели
- `docker compose up -d --build` поднимает PostgreSQL и бота; миграции применяются автоматически перед стартом бота.
- Данные БД переживают пересоздание контейнеров (именованный том).
- Все настройки — из того же `.env` (`TOKEN`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, ...).

## Не цели
- CI/CD, реестр образов, деплой-скрипты.
- Запуск тестов в контейнере.

## Антицели
- Секреты (`.env`, токен) не попадают в образ.
- Порт Postgres не торчит наружу.

## Подходы
Выбран **А**: compose с ботом и PostgreSQL. Отклонён Б (только бот + внешняя база) — на целевом сервере Postgres нет.

## Решения
- `Dockerfile`: `python:3.12-slim` (как локальный 3.12), непривилегированный пользователь, `CMD`: `alembic upgrade head && python -m src.app.main`.
- `docker-compose.yml`:
  - `db`: `postgres:16-alpine`, `POSTGRES_USER/PASSWORD/DB` из `DB_USER/DB_PASSWORD/DB_NAME`, том `pgdata`, healthcheck `pg_isready`, порт не публикуется.
  - `bot`: сборка из `.`, переменные передаются явно через подстановку `${...}` (а не `env_file`), `DB_HOST=db`, `DB_PORT=5432`, `depends_on: db (service_healthy)`, `restart: unless-stopped`.
- `.dockerignore`: `.env`, `.venv`, `.git`, `.idea`, `__pycache__`, `tests`, `docs`, `.superpowers`.
- `requirements.txt` → UTF-8, только рантайм-зависимости с текущими версиями: aiogram 3.23.0, SQLAlchemy 2.0.45, asyncpg 0.31.0, alembic 1.17.2, pydantic-settings 2.12.0, greenlet 3.3.0. Линтеры (black, ruff, mypy) переезжают в `requirements-dev.txt`; pandas/matplotlib/numpy/seaborn удаляются (код их не использует).
- README: раздел «Запуск в Docker».

## Проверка
Сборка образа и прогон миграций на настоящем Postgres в отдельном compose-проекте с фиктивным `.env` (реальный токен не используется, бот не стартует в Telegram).

## Остаётся строителю
Точные флаги healthcheck, текст README.
