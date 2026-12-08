from types import SimpleNamespace

from src.app.bot.handlers.game import (
    NewGame,
    create_new_game,
    create_skip_description_cb,
    desc_cb,
    desc_delete_cb,
    desc_input,
    drop_cb,
    drop_ok_cb,
    enter_game_money,
    game_cb,
    groups_cmd,
    leave_cb,
    leave_ok_cb,
)
from src.app.bot.handlers.start import start
from src.app.bot.states import DescInput
from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.db.repos.game_repo import GameRepo
from src.app.db.repos.player_repo import PlayerRepo
from src.app.services.assignment_service import AssignmentService
from src.app.services.game_service import GameService
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100


def buttons(markup) -> list[tuple[str, str]]:
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row] if markup else []


async def description(session, game_id):
    return (await GameService(session).get_game_info_by_id(game_id)).description


async def my_only_game(session):
    games = await GameService(session).list_my_games(OWNER)
    assert len(games) == 1
    return games[0]


# ---------- /create ----------

async def test_create_flow_with_description(session, state):
    await state.set_state(NewGame.processing_money)
    await state.update_data(name="Офис")

    money_msg = FakeMessage("1000", user_id=OWNER)
    await enter_game_money(money_msg, state, session)
    assert await state.get_state() == NewGame.processing_description.state
    assert buttons(money_msg.markups[-1]) == [("Пропустить", "dskip")]

    desc_msg = FakeMessage("Обмен 28.12 в переговорке", user_id=OWNER)
    await create_new_game(desc_msg, state, session)

    game = await my_only_game(session)
    assert game.money == "1000" and game.description == "Обмен 28.12 в переговорке"
    assert "🎉 Игра создана" in desc_msg.answers[-1] and "📝 Обмен 28.12" in desc_msg.answers[-1]
    assert await state.get_state() is None


async def test_create_flow_skip(session, state):
    await state.set_state(NewGame.processing_description)
    await state.update_data(name="Офис", money="1000")
    cb = FakeCallback("dskip", user_id=OWNER)

    await create_skip_description_cb(cb, state, session)

    game = await my_only_game(session)
    assert game.description is None
    assert "🎉 Игра создана" in cb.message.answers[-1]
    assert await state.get_state() is None


async def test_stale_skip_does_nothing(session, state):
    cb = FakeCallback("dskip", user_id=OWNER)

    await create_skip_description_cb(cb, state, session)

    assert await GameService(session).list_my_games(OWNER) == []


async def test_create_description_too_long(session, state):
    await state.set_state(NewGame.processing_description)
    await state.update_data(name="Офис", money="1000")
    msg = FakeMessage("x" * 1001, user_id=OWNER)

    await create_new_game(msg, state, session)

    assert "1000 символов" in msg.answers[-1]
    assert await state.get_state() == NewGame.processing_description.state
    assert await GameService(session).list_my_games(OWNER) == []


# ---------- «📝 Описание» ----------

async def test_desc_button_owner_only(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    cb = FakeCallback(f"desc_{game.id}", user_id=1)

    await desc_cb(cb, state, session)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await state.get_state() is None


async def test_desc_edit_and_show_screen(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"desc_{game.id}", user_id=OWNER)
    await desc_cb(cb, state, session)

    assert await state.get_state() == DescInput.waiting.state
    assert buttons(cb.message.markups[-1]) == [("Отмена", f"game_{game.id}")]

    msg = FakeMessage("<b>28.12</b>", user_id=OWNER)
    await desc_input(msg, state, session)

    assert await description(session, game.id) == "<b>28.12</b>"
    assert "📝 &lt;b&gt;28.12&lt;/b&gt;" in msg.answers[-1]
    assert ("📝 Описание", f"desc_{game.id}") in buttons(msg.markups[-1])
    assert await state.get_state() is None


async def test_desc_prompt_shows_current_and_delete_button(session, state):
    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "старое")
    cb = FakeCallback(f"desc_{game.id}", user_id=OWNER)

    await desc_cb(cb, state, session)

    assert "старое" in cb.message.answers[-1]
    assert buttons(cb.message.markups[-1])[0] == ("🗑 Удалить описание", f"descdel_{game.id}")


async def test_desc_too_long_keeps_state(session, state):
    game = await make_game(session, owner_id=OWNER)
    await desc_cb(FakeCallback(f"desc_{game.id}", user_id=OWNER), state, session)

    msg = FakeMessage("x" * 1001, user_id=OWNER)
    await desc_input(msg, state, session)

    assert "1000 символов" in msg.answers[-1]
    assert await state.get_state() == DescInput.waiting.state
    assert await description(session, game.id) is None


async def test_desc_delete(session, state):
    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "старое")
    await desc_cb(FakeCallback(f"desc_{game.id}", user_id=OWNER), state, session)
    cb = FakeCallback(f"descdel_{game.id}", user_id=OWNER)

    await desc_delete_cb(cb, state, session)

    assert await description(session, game.id) is None
    assert game.code in cb.message.edited_texts[-1]
    assert await state.get_state() is None


async def test_desc_delete_forbidden_for_participant(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    await GameService(session).set_description(game.id, OWNER, "старое")
    cb = FakeCallback(f"descdel_{game.id}", user_id=1)

    await desc_delete_cb(cb, state, session)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await description(session, game.id) == "старое"


async def test_game_button_cancels_desc_input(session, state):
    game = await make_game(session, owner_id=OWNER)
    await desc_cb(FakeCallback(f"desc_{game.id}", user_id=OWNER), state, session)

    await game_cb(FakeCallback(f"game_{game.id}", user_id=OWNER), state, session)

    assert await state.get_state() is None


async def test_command_mid_desc_input(session, state):
    game = await make_game(session, owner_id=OWNER)
    await desc_cb(FakeCallback(f"desc_{game.id}", user_id=OWNER), state, session)

    await groups_cmd(FakeMessage("/groups", user_id=OWNER), state, session)

    assert await state.get_state() is None
    assert await description(session, game.id) is None


# ---------- подтверждения ----------

async def test_leave_asks_confirmation_then_leaves(session):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)

    ask = FakeCallback(f"leave_{game.id}", user_id=1)
    await leave_cb(ask, session)
    assert "Точно выйти из «Игра»?" in ask.message.edited_texts[-1]
    assert buttons(ask.message.markups[-1]) == [("Да, выйти", f"leaveok_{game.id}"), ("Отмена", f"game_{game.id}")]
    assert await PlayerRepo(session).get_player_by_tg(game.id, 1) is not None

    ok = FakeCallback(f"leaveok_{game.id}", user_id=1)
    await leave_ok_cb(ok, session)
    assert await PlayerRepo(session).get_player_by_tg(game.id, 1) is None


async def test_drop_asks_confirmation_then_drops(session):
    game = await make_game(session, owner_id=OWNER)

    ask = FakeCallback(f"drop_{game.id}", user_id=OWNER)
    await drop_cb(ask, session)
    assert "Точно удалить «Игра»?" in ask.message.edited_texts[-1]
    assert buttons(ask.message.markups[-1]) == [("Да, удалить", f"dropok_{game.id}"), ("Отмена", f"game_{game.id}")]
    assert await GameRepo(session).get_game_by_id(game.id) is not None

    ok = FakeCallback(f"dropok_{game.id}", user_id=OWNER)
    await drop_ok_cb(ok, session)
    assert await GameRepo(session).get_game_by_id(game.id) is None
    assert ok.message.edited_texts[-1] == "Группа удалена 🗑️"


async def test_drop_confirmation_owner_only(session):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)

    ask = FakeCallback(f"drop_{game.id}", user_id=1)
    await drop_cb(ask, session)
    assert ask.alerts == ["Это может делать только админ игры"]
    assert ask.message.edited_texts == []

    ok = FakeCallback(f"dropok_{game.id}", user_id=1)
    await drop_ok_cb(ok, session)
    assert ok.alerts == ["Это может делать только админ игры"]
    assert await GameRepo(session).get_game_by_id(game.id) is not None


# ---------- описание в приглашении и в личке ----------

async def test_join_shows_description(session, state):
    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "обмен 28.12")
    msg = FakeMessage(f"/start {game.code}", user_id=1)

    await start(msg, state, SimpleNamespace(args=game.code), session)

    assert any("Вступаешь в <b>«Игра»</b>\n📝 обмен 28.12" in a for a in msg.answers)


async def test_draw_dm_has_description(session):
    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "обмен 28.12")
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    bot = FakeBot()

    await AssignmentService(session).draw_and_notify(bot, game.id, OWNER)

    assert len(bot.sent) == 3 and all("📝 обмен 28.12" in text for _, text in bot.sent)


async def test_leave_stranger_sees_nothing(session):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"leave_{game.id}", user_id=999)

    await leave_cb(cb, session)

    assert cb.alerts == ["Ты не участник этой игры"]
    assert cb.message.edited_texts == []


async def test_leave_owner_not_participant_refused(session):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"leave_{game.id}", user_id=OWNER)

    await leave_cb(cb, session)

    assert cb.alerts == ["Ты не участник этой игры"]
    assert cb.message.edited_texts == []


async def test_leave_after_draw_refused_without_confirmation(session):
    game = await make_game(session, owner_id=OWNER)
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    cb = FakeCallback(f"leave_{game.id}", user_id=1)

    await leave_cb(cb, session)

    assert cb.alerts == ["Подарки уже распределены — выйти нельзя"]
    assert cb.message.edited_texts == []


async def test_games_button_closes_desc_input(session, state):
    from src.app.bot.handlers.game import games_cb

    game = await make_game(session, owner_id=OWNER)
    await desc_cb(FakeCallback(f"desc_{game.id}", user_id=OWNER), state, session)

    await games_cb(FakeCallback("games", user_id=OWNER), state, session)

    assert await state.get_state() is None
