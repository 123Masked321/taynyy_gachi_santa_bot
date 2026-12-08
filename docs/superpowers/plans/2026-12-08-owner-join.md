# Создатель вступает кнопкой — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Кнопка «➕ Участвовать» для создателя-неучастника до жеребьёвки.

**Architecture:** `PlayerService.owner_join`; кнопка в `game_keyboard`; хендлер `ojoin_` в `game.py` ставит `StartRegistration.waiting_name` с `owner_game_id`; `finish_join` ветвится.

**Tech Stack:** aiogram 3.23, SQLAlchemy 2 async, pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-owner-join-design.md`

## Global Constraints

- Текст кнопки `➕ Участвовать`, `callback_data` `ojoin_{id}`, позиция — сразу после «Список участников».
- Создатель вступает при `open` и `locked`, не при `drawn`.
- Коммитов нет. UTF-8, LF.

## Review Focus

1. Не-создатель жмёт `ojoin_` → alert, ничего не создано → тест Task 2.
2. Создатель уже участник жмёт старую кнопку → экран игры, без дублей → тест Task 2.
3. Закрытый набор → создатель вступает; после жеребьёвки → отказ → тесты Task 1 и 2.
4. Обычный `/join` по ссылке не сломан (ветка `join_code`) → существующие тесты.
5. Двойная отправка имени → второй ответ «Ты уже в игре», состояние пожеланий не сброшено → тест Task 2.

---

### Task 1: Сервис и клавиатура

**Files:** Modify `src/app/services/player_service.py`, `src/app/bot/keyboards.py`; тесты в `tests/test_game_service.py`, `tests/test_messages.py`.

**Interfaces — Produces:** `PlayerService.owner_join(game_id: int, tg_id: int, name: str, username: str = "") -> JoinResult`; в `game_keyboard` кнопка `ojoin_{id}` при `is_owner and not is_participant and status != drawn`.

- [ ] **Step 1: Тесты:** `test_owner_join_open_and_locked`, `test_owner_join_refusals` (`forbidden`, `drawn`, `already_joined`, `not_found`), `test_owner_keyboard_join_button` (open/locked — есть, drawn/участник — нет); обновить ожидания `test_game_keyboard_owner_only`.
- [ ] **Step 2:** FAIL → **Step 3:** реализовать → **Step 4:** PASS.

### Task 2: Хендлеры

**Files:** Modify `src/app/bot/states.py` (перенос `StartRegistration`), `src/app/bot/handlers/start.py`, `src/app/bot/handlers/game.py`; Create `tests/test_owner_join.py`.

**Поведение:** `ojoin_{id}`: нет игры → alert «Игра не найдена»; не создатель → «Это может делать только админ игры»; уже участник → экран игры; `drawn` → «Подарки уже распределены»; иначе закрыть побочные диалоги, состояние `StartRegistration.waiting_name` с `owner_game_id`, вопрос имени. `finish_join` с `owner_game_id` → `owner_join` → экран пожеланий как после обычного вступления.

- [ ] **Step 1: Тесты:** `test_owner_join_button_asks_name`, `test_owner_join_name_then_wish_screen`, `test_owner_join_default_name`, `test_owner_join_locked_game`, `test_owner_join_stranger`, `test_owner_join_already_participant_shows_game`, `test_owner_join_after_draw`, `test_owner_join_double_name`.
- [ ] **Step 2:** FAIL → **Step 3:** реализовать → **Step 4:** `pytest tests -q` всё PASS; `import src.app.main` ok.
