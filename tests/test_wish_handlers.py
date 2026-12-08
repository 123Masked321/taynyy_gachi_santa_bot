from __future__ import annotations

from types import SimpleNamespace

from src.app.bot.handlers.game import wish_cb, wish_delete_cb, wish_done_cb, wish_input, wish_input_not_text
from src.app.bot.handlers.start import StartRegistration, finish_join
from src.app.bot.states import WishInput
from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.db.repos.wish_repo import WishRepo
from src.app.services.assignment_service import AssignmentService
from src.app.services.player_service import PlayerService
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100


def buttons(markup) -> list[tuple[str, str]]:
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row] if markup else []


async def texts(session, player_id) -> list[str]:
    return [w.text for w in await WishRepo(session).list_for_player(player_id)]


async def enter_wish_screen(state, game_id: int) -> None:
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game_id, changed_games=[])


async def test_finish_join_shows_empty_wish_screen(session, state):
    game = await make_game(session)
    await state.set_state(StartRegistration.waiting_name)
    await state.update_data(join_code=game.code)

    msg = FakeMessage("Ваня")
    await finish_join(msg, state, session)

    assert await state.get_state() == WishInput.waiting.state
    data = await state.get_data()
    assert data["game_id"] == game.id and data["changed_games"] == []
    assert "Ты участвуешь" in msg.answers[-1] and "🎁 Пока пусто" in msg.answers[-1]
    assert buttons(msg.markups[-1]) == [("✅ Готово", "wdone"), ("⬅️ К игре", f"wback_{game.id}")]


async def test_wish_cb_shows_list_and_enters_state(session, state):
    game = await make_game(session)
    await add_player(session, game, 1)
    await PlayerService(session).add_wishes(game.id, 1, "лего")
    cb = FakeCallback(f"wish_{game.id}")

    await wish_cb(cb, state, session)

    assert "1. лего" in cb.message.answers[-1]
    assert buttons(cb.message.markups[-1])[-2:] == [("✅ Готово", "wdone"), ("⬅️ К игре", f"wback_{game.id}")]
    assert await state.get_state() == WishInput.waiting.state
    assert (await state.get_data())["changed_games"] == []


async def test_wish_cb_not_joined_alerts(session, state):
    game = await make_game(session)
    cb = FakeCallback(f"wish_{game.id}", user_id=999)

    await wish_cb(cb, state, session)

    assert cb.alerts == ["Ты не участник этой игры"]
    assert await state.get_state() is None


async def test_wish_input_adds_and_marks_changed(session, state):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    await enter_wish_screen(state, game.id)

    msg = FakeMessage("носки\nлего")
    await wish_input(msg, state, session)

    assert await texts(session, p.id) == ["носки", "лего"]
    assert (await state.get_data())["changed_games"] == [game.id]
    assert await state.get_state() == WishInput.waiting.state
    assert "1. носки\n2. лего" in msg.answers[-1]
    assert ("❌ 2", f"wdel_{(await WishRepo(session).list_for_player(p.id))[1].id}") in buttons(msg.markups[-1])


async def test_wish_input_limit_messages(session, state):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    await enter_wish_screen(state, game.id)

    long_msg = FakeMessage("x" * 1001)
    await wish_input(long_msg, state, session)
    assert long_msg.answers[-1] == "Пункт длиннее 1000 символов — сократи и пришли снова"

    await PlayerService(session).add_wishes(game.id, 1, "\n".join(str(i) for i in range(20)))
    many_msg = FakeMessage("ещё")
    await wish_input(many_msg, state, session)
    assert many_msg.answers[-1] == "Максимум 20 пунктов — удали лишнее кнопками ❌"
    assert len(await texts(session, p.id)) == 20
    assert await state.get_state() == WishInput.waiting.state


async def test_wish_delete_from_old_message(session, state):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    wishes = (await PlayerService(session).add_wishes(game.id, 1, "a\nb\nc")).wishes
    # Пункт «a» уже удалили с другого экрана — старое сообщение всё ещё держит кнопку для «b».
    await PlayerService(session).remove_wish(1, wishes[0].id)

    cb = FakeCallback(f"wdel_{wishes[1].id}")
    await wish_delete_cb(cb, state, session)

    assert await texts(session, p.id) == ["c"]
    assert "1. c" in cb.message.edited_texts[-1]
    assert await state.get_state() == WishInput.waiting.state
    data = await state.get_data()
    assert data["game_id"] == game.id and data["changed_games"] == [game.id]

    again = FakeCallback(f"wdel_{wishes[1].id}")
    await wish_delete_cb(again, state, session)
    assert again.alerts == ["Пункт уже удалён"]
    assert await texts(session, p.id) == ["c"]


async def test_wish_delete_foreign_is_refused(session, state):
    game = await make_game(session)
    await add_player(session, game, 1)
    p2 = await add_player(session, game, 2)
    theirs = (await PlayerService(session).add_wishes(game.id, 2, "чужое")).wishes

    cb = FakeCallback(f"wdel_{theirs[0].id}", user_id=1)
    await wish_delete_cb(cb, state, session)

    assert cb.alerts == ["Пункт уже удалён"]
    assert await texts(session, p2.id) == ["чужое"]


async def _drawn_game(session):
    game = await make_game(session, owner_id=OWNER)
    players = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game.id, players[0].id)
    return game, giver


async def test_wish_done_before_draw_does_not_notify(session, state):
    game = await make_game(session)
    await add_player(session, game, 1)
    await enter_wish_screen(state, game.id)
    await state.update_data(changed_games=[game.id])

    cb = FakeCallback("wdone")
    await wish_done_cb(cb, state, session)

    assert cb.bot.sent == []
    assert cb.alerts == ["Сохранено ✅"] and cb.message.edited_markup
    assert await state.get_state() is None


async def test_wish_done_after_draw_without_changes_does_not_notify(session, state):
    game, giver = await _drawn_game(session)
    await enter_wish_screen(state, game.id)

    cb = FakeCallback("wdone")
    await wish_done_cb(cb, state, session)

    assert cb.bot.sent == []
    assert await state.get_state() is None


async def test_wish_done_after_draw_with_changes_notifies_santa(session, state):
    game, giver = await _drawn_game(session)
    await enter_wish_screen(state, game.id)
    await wish_input(FakeMessage("лего"), state, session)

    cb = FakeCallback("wdone")
    await wish_done_cb(cb, state, session)

    assert len(cb.bot.sent) == 1
    chat_id, text = cb.bot.sent[0]
    assert chat_id == giver.tg_id and "1. лего" in text
    assert await state.get_state() is None


async def test_wish_input_after_leaving_game(session, state):
    game = await make_game(session)
    await enter_wish_screen(state, game.id)

    msg = FakeMessage("носки")
    await wish_input(msg, state, session)

    assert "Ты больше не участник этой игры" in msg.answers[-1]
    assert await state.get_state() is None


async def test_wish_input_keeps_hidden_link(session, state):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    await enter_wish_screen(state, game.id)
    entity = SimpleNamespace(type="text_link", url="https://ozon.ru/t/1", offset=0, length=7)

    await wish_input(FakeMessage("вот это", entities=[entity]), state, session)

    assert await texts(session, p.id) == ["вот это", "https://ozon.ru/t/1"]


async def test_finish_join_race_keeps_first_handlers_wish_state(session, state):
    """Имя отправили дважды: первый хендлер уже вступил и ждёт пожелания — второй не должен это сломать."""
    game = await make_game(session)
    await add_player(session, game, 1)
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game.id, join_code=game.code, changed_games=[])

    msg = FakeMessage("Ваня")
    await finish_join(msg, state, session)

    assert await state.get_state() == WishInput.waiting.state
    assert "Ты уже в игре" in msg.answers[-1]


async def test_wish_input_not_text(state):
    msg = FakeMessage(None)
    await wish_input_not_text(msg)
    assert msg.answers == ["Пришли пожелания текстом 🙏"]


async def test_stale_delete_does_not_hijack_other_dialog(session, state):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    wishes = (await PlayerService(session).add_wishes(game.id, 1, "a\nb")).wishes
    await state.set_state(StartRegistration.waiting_name)
    await state.update_data(join_code="OTHER")

    cb = FakeCallback(f"wdel_{wishes[0].id}")
    await wish_delete_cb(cb, state, session)

    assert await texts(session, p.id) == ["b"]
    assert "1. b" in cb.message.edited_texts[-1]
    assert await state.get_state() == StartRegistration.waiting_name.state
    assert (await state.get_data())["join_code"] == "OTHER"


async def test_stale_done_does_not_wipe_other_dialog(session, state):
    await state.set_state(StartRegistration.waiting_name)
    await state.update_data(join_code="OTHER")

    cb = FakeCallback("wdone")
    await wish_done_cb(cb, state, session)

    assert await state.get_state() == StartRegistration.waiting_name.state
    assert cb.message.edited_markup


async def test_done_notifies_santas_of_every_changed_game(session, state):
    games = []
    for owner in (100, 200):
        game = await make_game(session, owner_id=owner)
        players = [await add_player(session, game, tg) for tg in (1, 2, 3)]
        await AssignmentService(session).draw_and_notify(FakeBot(), game.id, owner)
        giver = await AssignmentRepo(session).get_giver_player(game.id, players[0].id)
        games.append((game, giver))
    (game_a, giver_a), (game_b, giver_b) = games

    await enter_wish_screen(state, game_a.id)
    await wish_input(FakeMessage("для A"), state, session)
    # Не нажимая «Готово», открывает пожелания второй игры и тоже меняет их.
    await wish_cb(FakeCallback(f"wish_{game_b.id}"), state, session)
    await wish_input(FakeMessage("для B"), state, session)

    cb = FakeCallback("wdone")
    await wish_done_cb(cb, state, session)

    # Санта в обеих играх может оказаться одним человеком, поэтому проверяем пары, а не dict.
    assert len(cb.bot.sent) == 2
    assert any(chat == giver_a.tg_id and "для A" in text for chat, text in cb.bot.sent)
    assert any(chat == giver_b.tg_id and "для B" in text for chat, text in cb.bot.sent)
