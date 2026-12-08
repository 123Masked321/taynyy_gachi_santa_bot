from src.app.bot.handlers.game import owner_join_cb
from src.app.bot.handlers.start import StartRegistration, finish_join
from src.app.bot.states import WishInput
from src.app.db.repos.player_repo import PlayerRepo
from src.app.services.assignment_service import AssignmentService
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100


def callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []


async def press_join(session, state, game, user_id=OWNER) -> FakeCallback:
    cb = FakeCallback(f"ojoin_{game.id}", user_id=user_id)
    await owner_join_cb(cb, state, session)
    return cb


async def test_owner_join_button_asks_name(session, state):
    game = await make_game(session, owner_id=OWNER)

    cb = await press_join(session, state, game)

    assert await state.get_state() == StartRegistration.waiting_name.state
    assert (await state.get_data())["owner_game_id"] == game.id
    assert "Введи как ты будешь подписан" in cb.message.answers[-1]


async def test_owner_join_prompt_same_intro_as_link_join(session, state):
    from src.app.services.game_service import GameService

    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "обмен 28.12")

    cb = await press_join(session, state, game)

    assert cb.message.answers[-1].startswith("Вступаешь в <b>«Игра»</b>\n📝 обмен 28.12\n\n")


async def test_owner_join_name_then_wish_screen(session, state):
    game = await make_game(session, owner_id=OWNER)
    await press_join(session, state, game)

    msg = FakeMessage("Босс", user_id=OWNER)
    await finish_join(msg, state, session)

    player = await PlayerRepo(session).get_player_by_tg(game.id, OWNER)
    assert player.name == "Босс"
    assert await state.get_state() == WishInput.waiting.state
    assert (await state.get_data())["game_id"] == game.id
    assert "Ты в игре «Игра»" in msg.answers[-1]
    assert f"wback_{game.id}" in callbacks(msg.markups[-1])


async def test_owner_join_default_name(session, state):
    game = await make_game(session, owner_id=OWNER)
    await press_join(session, state, game)

    await finish_join(FakeMessage("-", user_id=OWNER), state, session)

    assert (await PlayerRepo(session).get_player_by_tg(game.id, OWNER)).name == f"User {OWNER}"


async def test_owner_join_locked_game(session, state):
    game = await make_game(session, owner_id=OWNER, status="locked")
    await press_join(session, state, game)

    await finish_join(FakeMessage("Босс", user_id=OWNER), state, session)

    assert await PlayerRepo(session).get_player_by_tg(game.id, OWNER) is not None


async def test_owner_join_stranger(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)

    cb = await press_join(session, state, game, user_id=1)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await state.get_state() is None


async def test_owner_join_already_participant_shows_game(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, OWNER)

    cb = await press_join(session, state, game)

    assert await state.get_state() is None
    assert game.code in cb.message.edited_texts[-1]
    assert f"ojoin_{game.id}" not in callbacks(cb.message.markups[-1])


async def test_owner_join_after_draw(session, state):
    game = await make_game(session, owner_id=OWNER)
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)

    cb = await press_join(session, state, game)

    assert cb.alerts == ["Подарки уже распределены"]
    assert await state.get_state() is None


async def test_owner_join_double_name(session, state):
    game = await make_game(session, owner_id=OWNER)
    await press_join(session, state, game)
    await finish_join(FakeMessage("Босс", user_id=OWNER), state, session)
    # Второе сообщение с именем обработалось после первого (данные первого шага ещё были прочитаны).
    await state.set_state(WishInput.waiting)
    await state.update_data(owner_game_id=game.id)

    msg = FakeMessage("Босс", user_id=OWNER)
    await finish_join(msg, state, session)

    assert "Ты уже в игре" in msg.answers[-1]
    assert await state.get_state() == WishInput.waiting.state
