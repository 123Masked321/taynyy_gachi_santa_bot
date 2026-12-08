from src.app.bot.handlers.game import game_cb, kick_cb, kick_input, kick_ok_cb, plist_cb
from src.app.bot.states import KickInput
from src.app.db.repos.player_repo import PlayerRepo
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100


def buttons(markup) -> list[tuple[str, str]]:
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row] if markup else []


async def tg_ids(session, game_id) -> list[int]:
    return [p.tg_id for p in await PlayerRepo(session).list_participants(game_id)]


async def game_with_players(session, owner_joined=False):
    game = await make_game(session, owner_id=OWNER)
    if owner_joined:
        await add_player(session, game, OWNER, name="Босс")
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    return game


async def test_plist_owner_has_kick_button(session):
    game = await game_with_players(session)
    cb = FakeCallback(f"plist_{game.id}", user_id=OWNER)

    await plist_cb(cb, session)

    assert buttons(cb.message.markups[-1]) == [("🚫 Выгнать", f"kick_{game.id}"), ("⬅️ К игре", f"back_{game.id}")]


async def test_plist_participant_no_kick(session):
    game = await game_with_players(session)
    cb = FakeCallback(f"plist_{game.id}", user_id=1)

    await plist_cb(cb, session)

    assert buttons(cb.message.markups[-1]) == [("⬅️ К игре", f"back_{game.id}")]


async def test_plist_after_draw_no_kick(session):
    game = await make_game(session, owner_id=OWNER, status="drawn")
    await add_player(session, game, 1)
    cb = FakeCallback(f"plist_{game.id}", user_id=OWNER)

    await plist_cb(cb, session)

    assert buttons(cb.message.markups[-1]) == [("⬅️ К игре", f"back_{game.id}")]


async def test_kick_full_flow(session, state):
    game = await game_with_players(session)

    ask = FakeCallback(f"kick_{game.id}", user_id=OWNER)
    await kick_cb(ask, state, session)
    assert await state.get_state() == KickInput.waiting.state
    assert "Пришли номера тех, кого выгнать, через запятую, например: 2, 3" in ask.message.answers[-1]
    assert buttons(ask.message.markups[-1]) == [("Отмена", f"game_{game.id}")]

    numbers = FakeMessage("1, 3", user_id=OWNER)
    await kick_input(numbers, state, session)
    assert numbers.answers[-1] == "Выгнать из «Игра»: p1, p3? Их пожелания удалятся."
    assert buttons(numbers.markups[-1]) == [("Да, выгнать", f"kickok_{game.id}"), ("Отмена", f"game_{game.id}")]
    assert await tg_ids(session, game.id) == [1, 2, 3]

    ok = FakeCallback(f"kickok_{game.id}", user_id=OWNER)
    await kick_ok_cb(ok, state, session)
    assert await tg_ids(session, game.id) == [2]
    assert sorted(chat for chat, _ in ok.bot.sent) == [1, 3]
    assert all(text == "Тебя исключили из игры «Игра»" for _, text in ok.bot.sent)
    assert ok.message.edited_texts[-1].startswith("Выгнаны: p1, p3")
    assert "1. p2" in ok.message.edited_texts[-1]
    assert await state.get_state() is None


async def test_kick_invalid_input_keeps_state(session, state):
    game = await game_with_players(session)
    await kick_cb(FakeCallback(f"kick_{game.id}", user_id=OWNER), state, session)

    bad = FakeMessage("2, x", user_id=OWNER)
    await kick_input(bad, state, session)
    assert bad.answers[-1] == "Не понял номера. Пришли числа через запятую, например: 2, 3"

    out = FakeMessage("9", user_id=OWNER)
    await kick_input(out, state, session)
    assert out.answers[-1] == "Таких номеров нет в списке (всего 3). Пришли снова"

    assert await state.get_state() == KickInput.waiting.state
    assert await tg_ids(session, game.id) == [1, 2, 3]


async def test_kick_self_refused(session, state):
    game = await game_with_players(session, owner_joined=True)
    await kick_cb(FakeCallback(f"kick_{game.id}", user_id=OWNER), state, session)

    msg = FakeMessage("1, 2", user_id=OWNER)
    await kick_input(msg, state, session)

    assert msg.answers[-1] == "Себя выгнать нельзя — для этого есть «Покинуть группу»"
    assert await state.get_state() == KickInput.waiting.state


async def test_kick_button_non_owner(session, state):
    game = await game_with_players(session)
    cb = FakeCallback(f"kick_{game.id}", user_id=1)

    await kick_cb(cb, state, session)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await state.get_state() is None


async def test_kickok_stale(session, state):
    game = await game_with_players(session)
    cb = FakeCallback(f"kickok_{game.id}", user_id=OWNER)

    await kick_ok_cb(cb, state, session)

    assert cb.alerts == ["Список устарел — открой «Список участников» заново"]
    assert await tg_ids(session, game.id) == [1, 2, 3]


async def test_kickok_non_owner_with_forged_state(session, state):
    game = await game_with_players(session)
    p1 = await PlayerRepo(session).get_player_by_tg(game.id, 1)
    await state.set_state(KickInput.waiting)
    await state.update_data(game_id=game.id, kick_ids=[p1.id])
    cb = FakeCallback(f"kickok_{game.id}", user_id=2)

    await kick_ok_cb(cb, state, session)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await tg_ids(session, game.id) == [1, 2, 3]


async def test_kicked_user_blocked_bot_still_kicked(session, state):
    game = await game_with_players(session)
    await kick_cb(FakeCallback(f"kick_{game.id}", user_id=OWNER), state, session)
    await kick_input(FakeMessage("2", user_id=OWNER), state, session)

    ok = FakeCallback(f"kickok_{game.id}", user_id=OWNER)
    ok.bot.fail_for = {2}
    await kick_ok_cb(ok, state, session)

    assert await tg_ids(session, game.id) == [1, 3]


async def test_cancel_closes_kick_input(session, state):
    game = await game_with_players(session)
    await kick_cb(FakeCallback(f"kick_{game.id}", user_id=OWNER), state, session)

    await game_cb(FakeCallback(f"game_{game.id}", user_id=OWNER), state, session)

    assert await state.get_state() is None


async def test_kick_prompt_shows_current_numbered_list(session, state):
    game = await game_with_players(session)
    # Старое сообщение со списком «1. p1 2. p2 3. p3»; p2 вышел, потом создатель жмёт «Выгнать».
    await PlayerRepo(session).remove_participant(game.id, 2)
    ask = FakeCallback(f"kick_{game.id}", user_id=OWNER)

    await kick_cb(ask, state, session)

    prompt = ask.message.answers[-1]
    assert "1. p1" in prompt and "2. p3" in prompt and "p2" not in prompt
    assert prompt.endswith("Пришли номера тех, кого выгнать, через запятую, например: 2, 3")


async def test_kickok_after_draw_closes_input(session, state):
    from src.app.services.assignment_service import AssignmentService

    game = await game_with_players(session)
    await kick_cb(FakeCallback(f"kick_{game.id}", user_id=OWNER), state, session)
    await kick_input(FakeMessage("1", user_id=OWNER), state, session)
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)

    ok = FakeCallback(f"kickok_{game.id}", user_id=OWNER)
    await kick_ok_cb(ok, state, session)

    assert ok.alerts == ["Подарки уже распределены — выгнать нельзя"]
    assert await state.get_state() is None
    assert await tg_ids(session, game.id) == [1, 2, 3]


async def test_kickok_double_tap_keeps_result(session, state):
    game = await game_with_players(session)
    p1 = await PlayerRepo(session).get_player_by_tg(game.id, 1)
    await PlayerRepo(session).remove_participant(game.id, 1)  # первое нажатие уже выгнало p1
    await state.set_state(KickInput.waiting)
    await state.update_data(game_id=game.id, kick_ids=[p1.id])

    second = FakeCallback(f"kickok_{game.id}", user_id=OWNER)
    await kick_ok_cb(second, state, session)

    assert second.alerts == ["Уже выгнаны — список обновлён"]
    assert second.message.edited_texts == []
    assert await state.get_state() is None
