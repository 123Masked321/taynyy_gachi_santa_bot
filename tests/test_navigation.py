from types import SimpleNamespace

from src.app.bot.handlers.game import (
    NewGame,
    back_cb,
    create_new_game,
    game_cb,
    games_cb,
    groups_cmd,
    leave_ok_cb,
    legacy_role_cb,
    wish_done_cb,
)
from src.app.bot.handlers.start import start
from src.app.bot.states import WishInput
from tests.conftest import FakeCallback, FakeMessage, add_player, make_game

OWNER = 100
EMPTY = "У тебя пока нет игр — создай: /create или вступи по ссылке-приглашению"


def callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []


def texts(markup) -> list[str]:
    return [b.text for row in markup.inline_keyboard for b in row] if markup else []


async def test_groups_lists_all_games(session, state):
    mine = await make_game(session, owner_id=OWNER)
    other = await make_game(session, owner_id=200)
    await add_player(session, other, OWNER)
    msg = FakeMessage("/groups", user_id=OWNER)

    await groups_cmd(msg, state, session)

    assert msg.answers[-1] == "🎁 Твои игры:"
    assert callbacks(msg.markups[-1]) == [f"game_{other.id}", f"game_{mine.id}"]
    assert texts(msg.markups[-1]) == ["🎁 Игра", "👑 Игра"]


async def test_groups_single_game_opens_screen(session, state):
    game = await make_game(session, owner_id=OWNER)
    msg = FakeMessage("/groups", user_id=OWNER)

    await groups_cmd(msg, state, session)

    assert game.code in msg.answers[-1]
    assert f"lock_{game.id}" in callbacks(msg.markups[-1])


async def test_groups_empty(session, state):
    msg = FakeMessage("/groups", user_id=OWNER)

    await groups_cmd(msg, state, session)

    assert msg.answers[-1] == EMPTY
    assert msg.markups[-1] is None


async def test_start_shows_games(session, state):
    game = await make_game(session, owner_id=OWNER)
    msg = FakeMessage("/start", user_id=OWNER)

    await start(msg, state, SimpleNamespace(args=None), session)

    assert "Тайный Гачи Санта" in msg.answers[-1]
    assert callbacks(msg.markups[-1]) == [f"game_{game.id}"]


async def test_start_without_games(session, state):
    msg = FakeMessage("/start", user_id=OWNER)

    await start(msg, state, SimpleNamespace(args=None), session)

    assert EMPTY in msg.answers[-1]
    assert msg.markups[-1] is None


async def test_game_button_without_state(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, OWNER)
    cb = FakeCallback(f"game_{game.id}", user_id=OWNER)

    await game_cb(cb, state, session)

    kb = callbacks(cb.message.markups[-1])
    assert f"wish_{game.id}" in kb and f"lock_{game.id}" in kb and kb[-1] == "games"
    assert game.code in cb.message.edited_texts[-1]


async def test_game_button_stranger(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"game_{game.id}", user_id=999)

    await game_cb(cb, state, session)

    assert cb.alerts == ["Игра не найдена"]
    assert cb.message.edited_texts == []


async def test_games_button_back_to_list(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback("games", user_id=OWNER)

    await games_cb(cb, state, session)

    assert cb.message.edited_texts[-1] == "🎁 Твои игры:"
    assert callbacks(cb.message.markups[-1]) == [f"game_{game.id}"]


async def test_legacy_role_button_shows_list(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback("role_owner", user_id=OWNER)

    await legacy_role_cb(cb, state, session)

    assert callbacks(cb.message.markups[-1]) == [f"game_{game.id}"]


async def test_legacy_back_with_view_suffix(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"back_{game.id}_p", user_id=OWNER)

    await back_cb(cb, state, session)

    assert f"lock_{game.id}" in callbacks(cb.message.markups[-1])


async def test_create_shows_game_screen(session, state):
    await state.set_state(NewGame.processing_description)
    await state.update_data(name="Офис", money="1000")
    msg = FakeMessage("1000", user_id=OWNER)

    await create_new_game(msg, state, session)

    assert "Игра создана" in msg.answers[-1] and "Офис" in msg.answers[-1]
    kb = callbacks(msg.markups[-1])
    assert any(c.startswith("lock_") for c in kb) and kb[-1] == "games"


async def test_wish_done_offers_open_game(session, state):
    game = await make_game(session)
    await add_player(session, game, 1)
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game.id, changed_games=[])
    cb = FakeCallback("wdone")

    await wish_done_cb(cb, state, session)

    assert callbacks(cb.message.markups[-1]) == [f"game_{game.id}"]
    assert await state.get_state() is None


async def test_leave_offers_games_list(session):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    cb = FakeCallback(f"leaveok_{game.id}", user_id=1)

    await leave_ok_cb(cb, session)

    assert cb.message.edited_texts[-1] == "Ты вышел из группы ✅"
    assert callbacks(cb.message.markups[-1]) == ["games"]


async def _wish_session_after_draw(session, state):
    """Разыгранная игра; игрок tg=1 добавил пожелание и ещё не нажал «Готово». Вернуть его Санту."""
    from src.app.bot.handlers.game import wish_input
    from src.app.db.repos.assignment_repo import AssignmentRepo
    from src.app.services.assignment_service import AssignmentService
    from tests.conftest import FakeBot

    game = await make_game(session, owner_id=OWNER)
    players = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game.id, players[0].id)
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game.id, changed_games=[])
    await wish_input(FakeMessage("лего"), state, session)
    return game, giver


async def test_leaving_wish_screen_via_games_button_notifies_santa(session, state):
    game, giver = await _wish_session_after_draw(session, state)
    cb = FakeCallback("games", user_id=1)

    await games_cb(cb, state, session)

    assert [chat for chat, _ in cb.bot.sent] == [giver.tg_id]
    assert await state.get_state() is None


async def test_leaving_wish_screen_via_game_button_notifies_santa(session, state):
    game, giver = await _wish_session_after_draw(session, state)
    cb = FakeCallback(f"game_{game.id}", user_id=1)

    await game_cb(cb, state, session)

    assert [chat for chat, _ in cb.bot.sent] == [giver.tg_id]
    assert await state.get_state() is None


async def test_groups_command_finishes_wish_session(session, state):
    game, giver = await _wish_session_after_draw(session, state)
    msg = FakeMessage("/groups", user_id=1)

    await groups_cmd(msg, state, session)

    assert [chat for chat, _ in msg.bot.sent] == [giver.tg_id]
    assert await state.get_state() is None


async def test_start_command_finishes_wish_session(session, state):
    game, giver = await _wish_session_after_draw(session, state)
    msg = FakeMessage("/start", user_id=1)

    await start(msg, state, SimpleNamespace(args=None), session)

    assert [chat for chat, _ in msg.bot.sent] == [giver.tg_id]
    assert await state.get_state() is None
