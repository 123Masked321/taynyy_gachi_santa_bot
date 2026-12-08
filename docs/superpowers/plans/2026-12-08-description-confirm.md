# Описание игры и подтверждения — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Описание игры (при создании и по кнопке) видно на экране, в приглашении и в личке Санте; «Удалить»/«Покинуть» требуют подтверждения.

**Architecture:** Колонка `games.description` + `GameService.set_description`; тексты в `messages.py`; FSM `NewGame.processing_description` и `DescInput.waiting`; подтверждения — отдельные callback `leaveok_`/`dropok_`.

**Tech Stack:** aiogram 3.23, SQLAlchemy 2 async, Alembic, pytest; Docker для миграции.

**Spec:** `docs/superpowers/specs/2026-12-08-description-confirm-design.md`

## Global Constraints

- `MAX_DESCRIPTION_LEN = 1000`; `strip()`; пустое → `None`.
- Тексты кнопок: `📝 Описание`, `Пропустить` (`dskip`), `🗑 Удалить описание` (`descdel_{id}`), `Отмена` (`game_{id}`), `Да, удалить` (`dropok_{id}`), `Да, выйти` (`leaveok_{id}`).
- Описание в текстах — блок `📝 {escaped}` после бюджета; нет описания — блока нет.
- Коммитов нет. UTF-8, LF. Миграция проверяется в Docker-проекте `santa-check` с фиктивным env, потом `down -v`.

## Review Focus

1. Не-создатель жмёт `desc_`/`descdel_` (подделка) → alert, описание не меняется → тест Task 1 (сервис) и Task 3.
2. Описание с `<`, `&` и ссылкой → экранировано на экране, в приглашении и в личке → тест Task 2.
3. 1001 символ → отказ с причиной, состояние ввода сохраняется → тест Task 3.
4. Старая `drop_`/`leave_` → только экран подтверждения, ничего не удалено; `dropok_` от не-создателя → отказ → тест Task 3.
5. Команда посреди ввода описания (`/groups`) → выполняется, диалог описания закрыт → тест Task 3.

---

### Task 1: Данные и сервис

**Files:** Modify `src/app/db/models.py`, `src/app/db/repos/game_repo.py`, `src/app/services/game_service.py`; Create `migrations/versions/d1e2f3a4b5c6_game_description.py` (`down_revision = 'c7d8e9f0a1b2'`), тесты в `tests/test_game_service.py`.

**Interfaces — Produces:**
- `Game.description: Mapped[str | None]` (`Text`, nullable).
- `GameRepo.create_game(name, money, code, owner_id, description: str | None = None)`; `GameRepo.set_description(game_id, description: str | None) -> None` (commit).
- `GameService.create_game(game_name, money, owner_id, description: str | None = None)`; `GameService.set_description(game_id, tg_id, text: str | None) -> str` → `ok` / `not_found` / `forbidden` / `too_long`; `MAX_DESCRIPTION_LEN = 1000` в `game_service.py`.
- `GameInfoDTO.description: str | None`.

- [ ] **Step 1: Тесты:** `test_create_game_with_description` (сохраняется, `"  "` → `None`), `test_set_description_owner_only` (владелец ok; участник/чужой → `forbidden`; нет игры → `not_found`), `test_set_description_limits` (1000 ok, 1001 → `too_long` без изменений, `None` очищает), `test_game_info_has_description`.
- [ ] **Step 2:** FAIL → **Step 3:** реализовать → **Step 4:** PASS.

### Task 2: Тексты и клавиатуры

**Files:** Modify `src/app/bot/messages.py`, `src/app/bot/keyboards.py`, `tests/test_messages.py`.

**Interfaces — Produces:**
- `description_block(description: str | None) -> str` (`""` или `"\n📝 {escaped}"`); вставляется в `game_info_text` после бюджета и в `draw_notification_text(..., wishes, description: str | None = None)` после строки бюджета.
- `join_intro_text(game_name: str, description: str | None) -> str` — `«Вступаешь в «{name}»»` + блок описания.
- `description_prompt_text(current: str | None) -> str`.
- `game_keyboard`: создателю `📝 Описание` (`desc_{id}`) перед «Удалить группу», при любом статусе.
- `description_skip_keyboard()`, `description_edit_keyboard(game_id, has_description: bool)` (`descdel_` только если есть), `confirm_keyboard(game_id, yes_text, yes_cb)` → `[yes] [Отмена → game_{id}]`.

- [ ] **Step 1: Тесты:** `test_description_block_escaped`, `test_game_info_with_and_without_description`, `test_draw_dm_contains_description`, `test_join_intro_text`, `test_owner_keyboard_has_description_button`, `test_description_keyboards`, `test_confirm_keyboard`; обновить ожидания `test_game_keyboard_owner_*`.
- [ ] **Step 2:** FAIL → **Step 3:** реализовать → **Step 4:** PASS.

### Task 3: Хендлеры

**Files:** Modify `src/app/bot/handlers/game.py`, `src/app/bot/handlers/start.py`, `src/app/bot/states.py` (`DescInput.waiting`), `src/app/services/assignment_service.py` (описание в личку); Create `tests/test_description_confirm.py`; поправить `tests/test_navigation.py` (`/create` теперь спрашивает описание).

**Поведение:**
- `/create`: после бюджета состояние `NewGame.processing_description`, текст `description_prompt_text(None)` + `description_skip_keyboard()`; текст → создать с описанием; `dskip` → создать без; > 1000 → отказ, состояние сохраняется. Ответ — «🎉 Игра создана!…» + экран игры.
- `desc_{id}`: только создатель (иначе alert «Это может делать только админ игры»); состояние `DescInput.waiting` с `game_id`; новое сообщение `description_prompt_text(current)` + `description_edit_keyboard`.
- текст в `DescInput.waiting` → `set_description`; `too_long` → отказ, состояние остаётся; `ok` → состояние очищено, новое сообщение с экраном игры.
- `descdel_{id}` → `set_description(None)`, состояние очищено, сообщение → экран игры.
- `game_{id}` очищает `DescInput` (Отмена).
- `leave_{id}` / `drop_{id}` → правка сообщения на «Точно выйти из «X»? Твои пожелания удалятся.» / «Точно удалить «X»? Все участники, пожелания и жеребьёвка пропадут.» + `confirm_keyboard`; `leaveok_`/`dropok_` → прежняя логика выхода/удаления.
- `/start CODE`: перед вопросом имени — `join_intro_text(game.name, game.description)`.
- Личка после жеребьёвки — с описанием.

- [ ] **Step 1: Тесты** `tests/test_description_confirm.py`: `test_create_flow_with_description`, `test_create_flow_skip`, `test_create_description_too_long`, `test_desc_button_owner_only`, `test_desc_edit_and_show_screen`, `test_desc_too_long_keeps_state`, `test_desc_delete`, `test_game_button_cancels_desc_input`, `test_command_mid_desc_input` (`/groups` закрывает), `test_leave_asks_confirmation_then_leaves`, `test_drop_asks_confirmation_then_drops`, `test_dropok_forbidden_for_participant`, `test_join_shows_description`, `test_draw_dm_has_description`.
- [ ] **Step 2:** FAIL → **Step 3:** реализовать → **Step 4:** `pytest tests -q` всё PASS; `import src.app.main` ok.

### Task 4: Миграция на PostgreSQL

- [ ] **Step 1:** `alembic heads` → одна голова `d1e2f3a4b5c6`.
- [ ] **Step 2:** `santa-check`: upgrade head на чистой базе; `\d games` → `description | text`; downgrade на `c7d8e9f0a1b2` → колонки нет; снова upgrade → ok. `down -v`, удалить образ.
