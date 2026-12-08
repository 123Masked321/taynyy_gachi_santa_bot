# Кнопка «⬅️ К игре» — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Из «Списка участников», «Моего получателя» и экрана пожеланий можно вернуться к экрану игры в том же виде.

**Architecture:** Вид (`a`/`p`) едет в `callback_data`; новый хендлер `back_` перерисовывает сообщение в экран игры через существующий `render_game_screen`; `wback_` = логика `wdone` + экран игры в виде участника.

**Tech Stack:** aiogram 3.23, pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-back-button-design.md`

## Global Constraints

- Подпись кнопки: `⬅️ К игре`. `callback_data`: `back_{game_id}_{a|p}`, `wback_{game_id}`, `plist_{game_id}_{a|p}`, `my_{game_id}_{a|p}`.
- `is_admin` только при `view == "a"` и `owner_id == tg_id`; экран игры — только при `GameService.can_view`.
- Старые кнопки без суффикса вида → вид участника.
- Коммитов нет. UTF-8, LF.

## Review Focus

1. Участник подделал `back_{id}_a` → получает вид участника, а не админский → тест в Task 2.
2. Чужой (не участник) жмёт `back_`/`wback_` → alert «Игра не найдена», сообщение не меняется → тест в Task 2.
3. Старая `plist_{id}` без суффикса → работает, кнопка назад ведёт в вид участника → тест в Task 2.
4. `wback_` посреди `/join` → диалог вступления не тронут, экран игры показан → тест в Task 2.
5. `wback_` после изменений и жеребьёвки → Санта уведомлён ровно один раз → тест в Task 2.

---

### Task 1: Клавиатуры

**Files:** Modify `src/app/bot/keyboards.py`, `tests/test_messages.py`

**Interfaces — Produces:**
- `game_keyboard(game_id, is_admin, status)` — `plist_`/`my_` получают суффикс `_a` при `is_admin`, иначе `_p`.
- `back_keyboard(game_id: int, view: str) -> InlineKeyboardMarkup` — одна кнопка `⬅️ К игре` → `back_{game_id}_{view}`.
- `wish_screen_keyboard(wish_ids: list[int], game_id: int)` — после «❌» последний ряд: `✅ Готово` (`wdone`) и `⬅️ К игре` (`wback_{game_id}`).

- [ ] **Step 1: Тесты:** `test_game_keyboard_passes_view` (админ: `plist_1_a`, `my_1_a`; участник: `plist_1_p`, `my_1_p`), `test_back_keyboard`, обновить `test_wish_screen_keyboard` (последний ряд `[("✅ Готово","wdone"), ("⬅️ К игре","wback_5")]` для `game_id=5`).
- [ ] **Step 2:** `pytest tests/test_messages.py -q` → FAIL.
- [ ] **Step 3:** Реализовать.
- [ ] **Step 4:** `pytest tests/test_messages.py -q` → PASS.

### Task 2: Хендлеры

**Files:** Modify `src/app/bot/handlers/game.py`, `src/app/bot/handlers/start.py`; Create `tests/test_back_button.py`; поправить вызовы `wish_screen_keyboard` в тестах.

**Interfaces:**
- Consumes: Task 1.
- Produces: `parse_game_view(data: str) -> tuple[int | None, str]` (`"plist_5_a"` → `(5, "a")`, `"plist_5"` → `(5, "p")`, мусор → `(None, "p")`); хендлеры `back_cb`, `wish_back_cb`; `plist_cb`/`my_cb` отвечают с `back_keyboard(game_id, view)`; `wish_screen(wishes, game_id)`.

- [ ] **Step 1: Тесты** `tests/test_back_button.py`: `test_parse_game_view`; `test_plist_has_back_button_with_view`; `test_my_receiver_has_back_button`; `test_back_owner_gets_admin_view` (кнопки содержат `lock_`); `test_back_forged_admin_view_for_participant` (нет `lock_`/`draw_`/`drop_`); `test_back_stranger_alerts`; `test_back_legacy_callback_without_view`; `test_wish_back_renders_game_and_notifies_once` (после жеребьёвки и изменения: 1 сообщение Санте, состояние очищено, экран игры в `edited_texts`); `test_wish_back_mid_join_keeps_dialog`.
- [ ] **Step 2:** `pytest tests/test_back_button.py -q` → FAIL.
- [ ] **Step 3:** Реализовать.
- [ ] **Step 4:** `pytest tests -q` → всё PASS; `python -c "import src.app.main"` → ok.
