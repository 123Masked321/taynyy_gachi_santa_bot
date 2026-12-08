# Быстрая навигация к играм — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Список игр без выбора роли в `/start` и `/groups`, единый экран игры по ролям, короткие переходы после действий.

**Architecture:** `GameService` отдаёт список моих игр и роли зрителя; клавиатура игры строится из ролей; хендлеры открывают экран игры по `game_{id}` в любой момент. FSM-группа `CheckGame` и выбор роли удаляются.

**Tech Stack:** aiogram 3.23, SQLAlchemy 2 async, pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-navigation-design.md`

## Global Constraints

- Подписи: `👑 {name}` / `🎁 {name}`, `⬅️ К списку игр` (`games`), `⬅️ К игре` (`back_{id}`), `🎁 Открыть игру` (`game_{id}`).
- Пустой список: `У тебя пока нет игр — создай: /create или вступи по ссылке-приглашению`. Заголовок списка: `🎁 Твои игры:`.
- Права — из БД при каждом нажатии; посторонний → alert `Игра не найдена`.
- Старые `role_*`, `plist_{id}_a|p`, `my_{id}_a|p`, `back_{id}_a|p` продолжают работать (суффикс игнорируется).
- Коммитов нет. UTF-8, LF.

## Review Focus

1. Создатель, который не участник, — нет «Мой получатель»/«Мои пожелания»/«Покинуть»; создатель-участник — обе группы кнопок → тест Task 1.
2. Посторонний жмёт `game_{id}` (без FSM-состояния) → alert, сообщение не меняется → тест Task 3.
3. Игра есть и как созданная, и как «участвую» → в списке один раз → тест Task 2.
4. `/groups` при одной игре → сразу экран игры; при нуле — текст-подсказка без кнопок → тест Task 3.
5. Старая `role_owner` / `back_{id}_a` → новый список / экран игры без ошибок → тест Task 3.

---

### Task 1: Клавиатуры и тексты

**Files:** Modify `src/app/bot/keyboards.py`, `src/app/bot/messages.py`, `tests/test_messages.py`

**Interfaces — Produces:**
- `game_keyboard(game_id: int, *, is_owner: bool, is_participant: bool, status: str)` — порядок: `plist_{id}`; участнику `my_{id}`, `wish_{id}`, `leave_{id}` (не `drawn`); создателю `lock_`/`unlock_` и `draw_` (не `drawn`), `drop_`; последней `games`.
- `games_list_keyboard(games: list[Game], tg_id: int)` — подписи из Global Constraints.
- `back_keyboard(game_id: int)` → `back_{id}`; `games_back_keyboard()` → `games`; `open_game_keyboard(game_id)` → `game_{id}`.
- `games_list_text(has_games: bool) -> str`.
- Удаляются: `role_keyboard`, `VIEW_ADMIN`, `VIEW_PLAYER`.

- [ ] **Step 1: Тесты:** `test_game_keyboard_owner_only`, `test_game_keyboard_participant_only`, `test_game_keyboard_owner_participant` (для `open`/`drawn`), `test_games_list_keyboard_marks_owned`, `test_small_keyboards`, `test_games_list_text`; удалить `test_game_keyboard_passes_view`, обновить `test_back_keyboard`, `test_wish_button_for_participant_any_status`.
- [ ] **Step 2:** `pytest tests/test_messages.py -q` → FAIL.
- [ ] **Step 3:** Реализовать.
- [ ] **Step 4:** → PASS.

### Task 2: Сервис

**Files:** Modify `src/app/services/game_service.py`; Create `tests/test_game_service.py`

**Interfaces — Produces:**
- `GameService.list_my_games(tg_id: int) -> list[Game]` — созданные ∪ где участник, без дублей, `id` по убыванию.
- `GameService.viewer_roles(game_id: int, tg_id: int) -> tuple[bool, bool] | None` — `(is_owner, is_participant)`; `None`, если игры нет или зритель ни то ни другое.
- `get_games_by_role` удаляется.

- [ ] **Step 1: Тесты:** `test_list_my_games_union_without_duplicates_newest_first`, `test_list_my_games_empty`, `test_viewer_roles` (владелец, участник, владелец-участник, посторонний → `None`, нет игры → `None`).
- [ ] **Step 2:** `pytest tests/test_game_service.py -q` → FAIL. **Step 3:** реализовать. **Step 4:** → PASS.

### Task 3: Хендлеры

**Files:** Modify `src/app/bot/handlers/game.py`, `src/app/bot/handlers/start.py`; Create `tests/test_navigation.py`; обновить `tests/test_back_button.py`, `tests/test_invite_link.py`.

**Interfaces:**
- Consumes: Task 1, Task 2.
- `render_game_screen(callback, session, *, game_id)` — роли через `viewer_roles`; `None` → alert `Игра не найдена`, `False`.
- `send_games_list(message, session, tg_id, *, auto_open: bool)`; хендлеры: `/groups` (`auto_open=True`), `/start` без аргументов (приветствие + список, `auto_open=False`), `games` (правка сообщения в список), `game_{id}` (без фильтра состояния), `role_*` (старые → список), `back_{id}[_x]`.
- `/create` → ответ `game_created_text` + экран игры с клавиатурой.
- `wdone` → клавиатура `open_game_keyboard(game_id)`, если в сессии был `game_id`, иначе убрать.
- `leave_`/`drop_` → текст результата + `games_back_keyboard()`.
- `plist_`/`my_` → `back_keyboard(game_id)`.
- Удаляются `CheckGame`, `check_role`, `check_game` (заменён), `parse_game_view`, `show_game` (влит в `render_game_screen`).

- [ ] **Step 1: Тесты** `tests/test_navigation.py`: `test_groups_lists_all_games`, `test_groups_single_game_opens_screen`, `test_groups_empty`, `test_start_shows_games`, `test_start_without_games`, `test_game_button_without_state`, `test_game_button_stranger`, `test_games_button_back_to_list`, `test_legacy_role_button_shows_list`, `test_legacy_back_with_view_suffix`, `test_create_shows_game_screen`, `test_wish_done_offers_open_game`, `test_leave_offers_games_list`.
- [ ] **Step 2:** `pytest tests/test_navigation.py -q` → FAIL. **Step 3:** реализовать. **Step 4:** `pytest tests -q` → всё PASS; `import src.app.main` → ok.
