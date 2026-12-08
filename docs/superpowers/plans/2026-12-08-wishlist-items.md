# Пожелания списком — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Пожелания — список пунктов: добавление сообщениями (строка = пункт), удаление кнопками «❌ N», уведомление Санты по «✅ Готово».

**Architecture:** Новая таблица `wishes` + `WishRepo`; колонка `players.wish` удаляется миграцией с переносом данных. Логика списка — в `PlayerService`. Экран пожеланий — одно сообщение (текст + клавиатура), FSM `WishInput.waiting` с данными `game_id`, `changed`.

**Tech Stack:** Python 3.12, aiogram 3.23, SQLAlchemy 2 async, Alembic, pytest + aiosqlite; Docker для проверки миграции на PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-08-wishlist-items-design.md`

## Global Constraints

- До **20** пунктов на игрока, пункт до **1000** символов; строки `strip()`, пустые пропускаются; сообщение, нарушающее лимит, не добавляется целиком.
- Весь пользовательский текст в сообщениях — через `html.escape`.
- Изменивший пожелания ничего не узнаёт о своём Санте; уведомление Санте — только по «Готово», только если игра `drawn` и за сессию были изменения.
- Удаление проверяет владельца пункта; чужой/несуществующий пункт → `not_found`, ничего не удаляется.
- Коммитов нет. Файлы UTF-8, LF. Проверки в Docker — проект `santa-check` с фиктивным env из scratchpad, потом `down -v` и удаление образа.

## Review Focus

1. Многострочное сообщение с пустыми строками и ссылкой → пустые пропущены, ссылка — целый пункт → тест в Task 3.
2. Сообщение, которое вывело бы за 20 пунктов, или строка > 1000 → ничего не добавлено, понятная причина → тесты в Task 3 и Task 4.
3. «❌» на старом сообщении со списком после других изменений → удаляется нужный пункт (по id); повторное нажатие → alert «Пункт уже удалён», без падения → тест в Task 4.
4. Подделанный `wdel_<чужой id>` → `not_found`, пункт цел → тест в Task 3.
5. Перенос данных миграцией: непустой `players.wish` → один пункт, `NULL` → ни одного; downgrade склеивает обратно → проверка в Task 5 на PostgreSQL.

---

### Task 1: Таблица `wishes`, `WishRepo`, миграция

**Files:**
- Modify: `src/app/db/models.py` (новая модель `Wish`; убрать `Player.wish`), `src/app/db/repos/player_repo.py` (убрать `set_wish`), `tests/conftest.py` (`PRAGMA foreign_keys=ON` для SQLite через `event.listens_for(engine.sync_engine, "connect")`), `tests/test_repos.py` (убрать тесты `set_wish`)
- Create: `src/app/db/repos/wish_repo.py`, `migrations/versions/c7d8e9f0a1b2_wishes_list.py` (`down_revision = 'b3f1c2d4e5a6'`)

**Interfaces:**
- Produces:
  - `Wish`: `__tablename__ = "wishes"`, `id`, `player_id` (FK `players.id`, `ondelete="CASCADE"`, `index=True`), `text: Mapped[str]` (`Text`, not null)
  - `WishRepo(session)`: `list_for_player(player_id: int) -> list[Wish]` (по `id`), `count_for_player(player_id: int) -> int`, `add_many(player_id: int, texts: list[str]) -> None` (commit), `get(wish_id: int) -> Wish | None`, `delete(wish_id: int) -> None` (commit)
  - Миграция upgrade: `create_table('wishes', ...)`, индекс `ix_wishes_player_id`, `INSERT INTO wishes (player_id, text) SELECT id, wish FROM players WHERE wish IS NOT NULL AND btrim(wish) <> ''`, `drop_column('players','wish')`. Downgrade: `add_column('players', wish Text nullable)`, `UPDATE players p SET wish = (SELECT string_agg(text, E'\n' ORDER BY id) FROM wishes w WHERE w.player_id = p.id)`, `drop_table('wishes')`.
- [ ] **Step 1: Тесты** `tests/test_wish_repo.py`:
  - `test_add_many_and_list_in_order` — `add_many(p.id, ["a","b"])`, потом `["c"]` → тексты `["a","b","c"]`, `count_for_player == 3`.
  - `test_delete` — удалить второй → `["a","c"]`; `get(deleted_id) is None`.
  - `test_wishes_deleted_with_player` — `PlayerRepo.remove_participant` → `list_for_player == []`.
- [ ] **Step 2:** `.venv/Scripts/python.exe -m pytest tests/test_wish_repo.py -q` → FAIL (нет `wish_repo`).
- [ ] **Step 3:** Реализовать модель, репозиторий, миграцию, pragma; убрать `Player.wish`/`set_wish` и их тесты.
- [ ] **Step 4:** `pytest tests/test_wish_repo.py tests/test_repos.py -q` → PASS (остальные тесты, завязанные на старое `wish`, чинятся в Task 2–4).

### Task 2: Тексты и клавиатура

**Files:**
- Modify: `src/app/bot/messages.py`, `src/app/bot/keyboards.py`, `tests/test_messages.py`

**Interfaces:**
- Produces (пункты экранируются):
  - `wish_block(wishes: list[str]) -> str` → `"🎁 Пожелания:\n1. …\n2. …"` или `"🎁 Пожеланий нет"`
  - `receiver_text(name, username, wishes: list[str])`, `draw_notification_text(game_name, receiver_name, receiver_username, money, wishes: list[str])`, `wish_updated_text(game_name, wishes: list[str])` — как сейчас, но со списком
  - `wish_screen_text(wishes: list[str]) -> str` — `"🎁 Твои пожелания:\n1. …"` (или `"🎁 Пока пусто"`) + `"\n\nПришли сообщение — добавлю (каждая строка — отдельный пункт). Убрать — кнопки ❌, закончить — «✅ Готово»."`
  - `wish_screen_keyboard(wish_ids: list[int]) -> InlineKeyboardMarkup` — «❌ 1»…«❌ N» (`wdel_{id}`), по 5 в ряд, последним рядом «✅ Готово» (`wdone`)
  - Удаляются: `wish_prompt_text`, `wish_cancel_keyboard`
- [ ] **Step 1: Тесты** (заменить старые wish-тесты): `test_wish_block_numbered_and_escaped` (`["<b>", "https://x.y/1"]` → `"1. &lt;b&gt;"`, `"2. https://x.y/1"`), `test_wish_block_empty`, `test_receiver_and_draw_texts_list`, `test_wish_screen_text_empty_and_filled`, `test_wish_screen_keyboard` (`[7, 9]` → `("❌ 1","wdel_7")`, `("❌ 2","wdel_9")`, последняя кнопка `("✅ Готово","wdone")`; `[]` → только «Готово»).
- [ ] **Step 2:** `pytest tests/test_messages.py -q` → FAIL.
- [ ] **Step 3:** Реализовать.
- [ ] **Step 4:** `pytest tests/test_messages.py -q` → PASS.

### Task 3: Сервисы

**Files:**
- Modify: `src/app/services/player_service.py`, `src/app/services/assignment_service.py`, `tests/test_wish_service.py` (переписать), `tests/test_assignment_service.py`

**Interfaces:**
- Consumes: Task 1 (`WishRepo`), Task 2 (тексты со списками)
- Produces:
  - `MAX_WISHES = 20`, `MAX_WISH_LEN = 1000`
  - `@dataclass(frozen=True) WishListResult(ok: bool, reason: str, game_id: int | None = None, wishes: tuple[Wish, ...] = ())`; reasons: `ok`, `not_joined`, `empty`, `too_long`, `too_many`, `not_found`
  - `PlayerService.get_wishes(game_id, tg_id) -> WishListResult`
  - `PlayerService.add_wishes(game_id, tg_id, text: str) -> WishListResult` — разбор по строкам по Global Constraints
  - `PlayerService.remove_wish(tg_id, wish_id) -> WishListResult` — `game_id` берётся из игрока-владельца
  - `PlayerService.notify_santa(bot, game_id, tg_id) -> bool` — `wish_updated_text` с текущим списком дарителю, если игра `drawn`; ошибка отправки → `False`
  - `MyReceiverResult.receiver_wishes: tuple[str, ...] = ()`; личка в `draw_and_notify` — со списком
  - Удаляются: `WishResult`, `get_wish`, `update_wish`
- [ ] **Step 1: Тесты** `tests/test_wish_service.py`:
  - `test_add_wishes_splits_lines_skips_blank` — `"носки\n\n  https://ozon.ru/t/1  \nлего"` → 3 пункта, ссылка целиком.
  - `test_add_wishes_appends` — два вызова → пункты из обоих по порядку.
  - `test_add_wishes_empty` — `"  \n "` → `empty`, ничего не добавлено.
  - `test_add_wishes_too_long_adds_nothing` — `"ok\n" + "x"*1001` → `too_long`, 0 пунктов; `"x"*1000` → ok.
  - `test_add_wishes_limit` — 19 пунктов, затем сообщение из 2 строк → `too_many`, осталось 19; одна строка → ok, 20.
  - `test_remove_wish_own_and_foreign` — свой → ok, `game_id` верный; чужой `wish_id` (другой tg) → `not_found`, пункт цел; несуществующий → `not_found`.
  - `test_not_joined` — `get_wishes`/`add_wishes` для чужого tg → `not_joined`.
  - `test_notify_santa_after_draw` — после жеребьёвки → `True`, одно сообщение дарителю со всеми пунктами; до жеребьёвки → `False`, ничего не отправлено; даритель заблокировал бота → `False`.
- [ ] **Step 2: Тесты** `tests/test_assignment_service.py` — `test_draw_dm_contains_wishes`, `test_get_my_receiver_returns_wishes` (со списком из 2 пунктов).
- [ ] **Step 3:** `pytest tests/test_wish_service.py tests/test_assignment_service.py -q` → FAIL.
- [ ] **Step 4:** Реализовать.
- [ ] **Step 5:** те же тесты → PASS.

### Task 4: Хендлеры

**Files:**
- Modify: `src/app/bot/handlers/game.py`, `src/app/bot/handlers/start.py`, `tests/test_wish_handlers.py` (переписать wish-часть), `tests/conftest.py` (`FakeMessage.edit_text` уже есть; добавить сохранение `reply_markup` при `edit_text`)

**Interfaces:**
- Consumes: Task 2 (`wish_screen_text`, `wish_screen_keyboard`), Task 3 (методы `PlayerService`)
- Поведение:
  - `finish_join` → состояние `WishInput.waiting`, данные `game_id`, `changed=False`; ответ «Ты участвуешь в «…»» + экран (пустой, только «Готово»).
  - `wish_` → `get_wishes`; `not_joined` → alert «Ты не участник этой игры»; иначе состояние как выше, новое сообщение-экран.
  - текст в `WishInput.waiting` → `add_wishes(text_with_hidden_links)`; `too_long` → «Пункт длиннее 1000 символов — сократи и пришли снова»; `too_many` → «Максимум 20 пунктов — удали лишнее кнопками ❌»; `empty` → без ответа; `not_joined` → «Ты больше не участник этой игры», `state.clear()`; `ok` → `changed=True`, новое сообщение-экран.
  - `wdel_<id>` → `remove_wish`; `not_found` → alert «Пункт уже удалён»; `ok` → состояние `WishInput.waiting` с `game_id` из результата и `changed=True`, `edit_text` экрана на этом же сообщении.
  - `wdone` → если состояние `WishInput.waiting` и `changed` → `notify_santa`; `state.clear()`; `edit_reply_markup(None)`; `callback.answer("Сохранено ✅")`.
  - `my_` → `receiver_text(..., list(res.receiver_wishes))`.
  - Удаляются `wish_cancel_cb` и `wishcancel`.
- [ ] **Step 1: Тесты** (`tests/test_wish_handlers.py`): `test_finish_join_shows_empty_wish_screen`, `test_wish_input_adds_and_marks_changed`, `test_wish_input_limit_messages` (too_long, too_many), `test_wish_delete_from_old_message` (удаление по id + повторное → alert), `test_wish_done_notifies_santa_only_if_changed_and_drawn` (до жеребьёвки — нет; после, без изменений — нет; после, с изменением — одно сообщение дарителю), `test_wish_cb_not_joined_alerts`, `test_wish_input_after_leaving_game`, `test_wish_input_keeps_hidden_link`, `test_finish_join_race_keeps_first_handlers_wish_state`, `test_wish_input_not_text`.
- [ ] **Step 2:** `pytest tests/test_wish_handlers.py -q` → FAIL.
- [ ] **Step 3:** Реализовать.
- [ ] **Step 4:** `pytest tests -q` → всё PASS; `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "import src.app.main"` → без ошибок.

### Task 5: Миграция на PostgreSQL и финальная проверка

- [ ] **Step 1:** `.venv/Scripts/alembic.exe heads` → одна голова `c7d8e9f0a1b2`.
- [ ] **Step 2:** В `santa-check`: `up -d db`, `run --rm bot alembic upgrade b3f1c2d4e5a6`; вставить игру и двух игроков (`wish='носки\nлего'` и `wish=NULL`) через `psql`; `alembic upgrade head` → в `wishes` ровно 1 строка с текстом `носки\nлего`, колонки `players.wish` нет; `alembic downgrade b3f1c2d4e5a6` → `players.wish` у первого `носки\nлего`, у второго `NULL`; снова `upgrade head` → без ошибок.
- [ ] **Step 3:** `down -v`, удалить образ `santa-check-bot`.
- [ ] **Step 4:** `pytest tests -q` → всё PASS.
