from src.app.bot.handlers.game import game_cb, money_cb, money_input
from src.app.bot.states import MoneyInput
from src.app.services.assignment_service import AssignmentService
from src.app.services.game_service import GameService
from tests.conftest import FakeBot, FakeCallback, FakeMessage, add_player, make_game

OWNER = 100
DRAWN = "Подарки уже распределены — бюджет менять нельзя"


def buttons(markup) -> list[tuple[str, str]]:
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row] if markup else []


async def money(session, game_id) -> str:
    return (await GameService(session).get_game_info_by_id(game_id)).money


async def test_money_button_owner_only(session, state):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    cb = FakeCallback(f"money_{game.id}", user_id=1)

    await money_cb(cb, state, session)

    assert cb.alerts == ["Это может делать только админ игры"]
    assert await state.get_state() is None


async def test_money_edit_flow(session, state):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"money_{game.id}", user_id=OWNER)
    await money_cb(cb, state, session)

    assert await state.get_state() == MoneyInput.waiting.state
    assert "Сейчас: <b>1000</b>" in cb.message.answers[-1]
    assert buttons(cb.message.markups[-1]) == [("Отмена", f"game_{game.id}")]

    msg = FakeMessage("до <50$>", user_id=OWNER)
    await money_input(msg, state, session)

    assert await money(session, game.id) == "до <50$>"
    assert "до &lt;50$&gt;" in msg.answers[-1]
    assert await state.get_state() is None


async def test_money_too_long_keeps_state(session, state):
    game = await make_game(session, owner_id=OWNER)
    await money_cb(FakeCallback(f"money_{game.id}", user_id=OWNER), state, session)

    msg = FakeMessage("x" * 101, user_id=OWNER)
    await money_input(msg, state, session)

    assert msg.answers[-1] == "Бюджет — до 100 символов. Сократи и пришли снова:"
    assert await state.get_state() == MoneyInput.waiting.state
    assert await money(session, game.id) == "1000"


async def test_money_button_after_draw(session, state):
    game = await make_game(session, owner_id=OWNER, status="drawn")
    cb = FakeCallback(f"money_{game.id}", user_id=OWNER)

    await money_cb(cb, state, session)

    assert cb.alerts == [DRAWN]
    assert await state.get_state() is None


async def test_money_draw_between_prompt_and_input(session, state):
    game = await make_game(session, owner_id=OWNER)
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    await money_cb(FakeCallback(f"money_{game.id}", user_id=OWNER), state, session)
    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)

    msg = FakeMessage("500", user_id=OWNER)
    await money_input(msg, state, session)

    assert msg.answers[-1] == DRAWN
    assert await state.get_state() is None
    assert await money(session, game.id) == "1000"


async def test_cancel_closes_money_input(session, state):
    game = await make_game(session, owner_id=OWNER)
    await money_cb(FakeCallback(f"money_{game.id}", user_id=OWNER), state, session)

    await game_cb(FakeCallback(f"game_{game.id}", user_id=OWNER), state, session)

    assert await state.get_state() is None


async def test_draw_dm_uses_new_budget(session, state):
    game = await make_game(session, owner_id=OWNER)
    for tg in (1, 2, 3):
        await add_player(session, game, tg)
    await money_cb(FakeCallback(f"money_{game.id}", user_id=OWNER), state, session)
    await money_input(FakeMessage("до 50$", user_id=OWNER), state, session)
    bot = FakeBot()

    await AssignmentService(session).draw_and_notify(bot, game.id, OWNER)

    assert all("до 50$" in text and "1000" not in text for _, text in bot.sent)
