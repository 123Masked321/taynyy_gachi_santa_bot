from src.app.bot.handlers.game import back_cb, my_cb, plist_cb, wish_back_cb, wish_input
from src.app.bot.handlers.start import StartRegistration
from src.app.bot.states import WishInput
from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.services.assignment_service import AssignmentService
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100
ADMIN_ONLY = ("lock_", "unlock_", "draw_", "drop_")


def callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []


def has_admin_buttons(markup) -> bool:
    return any(cb.startswith(ADMIN_ONLY) for cb in callbacks(markup))


async def test_plist_has_back_button(session):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"plist_{game.id}_a", user_id=OWNER)

    await plist_cb(cb, session)

    assert callbacks(cb.message.markups[-1]) == [f"back_{game.id}"]


async def test_my_receiver_has_back_button(session):
    game = await make_game(session, owner_id=OWNER)
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    cb = FakeCallback(f"my_{game.id}_p", user_id=1)

    await my_cb(cb, session)

    assert "Твой получатель" in cb.message.answers[-1]
    assert callbacks(cb.message.markups[-1]) == [f"back_{game.id}"]


async def test_back_owner_gets_admin_view(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"back_{game.id}_a", user_id=OWNER)

    await back_cb(cb, state, session)

    assert game.code in cb.message.edited_texts[-1]
    assert has_admin_buttons(cb.message.markups[-1])


async def test_back_forged_admin_view_for_participant(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    cb = FakeCallback(f"back_{game.id}_a", user_id=1)

    await back_cb(cb, state, session)

    assert cb.message.edited_texts
    assert not has_admin_buttons(cb.message.markups[-1])
    assert f"wish_{game.id}" in callbacks(cb.message.markups[-1])


async def test_back_stranger_alerts(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"back_{game.id}_p", user_id=999)

    await back_cb(cb, state, session)

    assert cb.alerts == ["Игра не найдена"]
    assert cb.message.edited_texts == []


async def test_back_legacy_callback_without_view(session):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    cb = FakeCallback(f"plist_{game.id}", user_id=1)

    await plist_cb(cb, session)

    assert callbacks(cb.message.markups[-1]) == [f"back_{game.id}"]


async def test_wish_back_renders_game_and_notifies_once(session, state):
    game = await make_game(session, owner_id=OWNER)
    players = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game.id, players[0].id)
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game.id, changed_games=[])
    await wish_input(FakeMessage("лего"), state, session)

    cb = FakeCallback(f"wback_{game.id}", user_id=1)
    await wish_back_cb(cb, state, session)

    assert len(cb.bot.sent) == 1 and cb.bot.sent[0][0] == giver.tg_id
    assert await state.get_state() is None
    assert game.code in cb.message.edited_texts[-1]
    assert not has_admin_buttons(cb.message.markups[-1])


async def test_wish_back_mid_join_keeps_dialog(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    await state.set_state(StartRegistration.waiting_name)
    await state.update_data(join_code="OTHER")

    cb = FakeCallback(f"wback_{game.id}", user_id=1)
    await wish_back_cb(cb, state, session)

    assert await state.get_state() == StartRegistration.waiting_name.state
    assert game.code in cb.message.edited_texts[-1]


async def test_wish_back_stranger_alerts(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"wback_{game.id}", user_id=999)

    await wish_back_cb(cb, state, session)

    assert cb.alerts == ["Игра не найдена"]
    assert cb.message.edited_texts == []


async def test_wish_back_on_unviewable_game_still_finishes_session(session, state):
    # Сессия с изменениями в разыгранной игре A; «К игре» нажата на старом экране игры B, из которой человек вышел.
    game_a = await make_game(session, owner_id=OWNER)
    players = [await add_player(session, game_a, tg) for tg in (1, 2, 3)]
    await AssignmentService(session).draw_and_notify(FakeBot(), game_a.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game_a.id, players[0].id)
    game_b = await make_game(session, owner_id=200)
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game_a.id, changed_games=[])
    await wish_input(FakeMessage("лего"), state, session)

    cb = FakeCallback(f"wback_{game_b.id}", user_id=1)
    await wish_back_cb(cb, state, session)

    assert cb.alerts == ["Игра не найдена"]
    assert await state.get_state() is None
    assert len(cb.bot.sent) == 1 and cb.bot.sent[0][0] == giver.tg_id
