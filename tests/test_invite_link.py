from src.app.bot.handlers.game import NewGame, create_new_game, render_game_screen
from tests.conftest import FakeCallback, FakeMessage, add_player, make_game


async def test_created_game_link_uses_bot_username(session, state):
    await state.set_state(NewGame.processing_description)
    await state.update_data(name="Офис", money="1000")
    msg = FakeMessage("1000", user_id=100)
    msg.bot.username = "my_santa_bot"

    await create_new_game(msg, state, session)

    assert "https://t.me/my_santa_bot?start=" in msg.answers[-1]
    assert "taynyy_gachi_santa_bot" not in msg.answers[-1]


async def test_game_screen_link_uses_bot_username(session):
    game = await make_game(session)
    await add_player(session, game, 1)
    cb = FakeCallback(f"game_{game.id}")
    cb.bot.username = "my_santa_bot"

    await render_game_screen(cb, session, game_id=game.id)

    assert f"https://t.me/my_santa_bot?start={game.code}" in cb.message.edited_texts[-1]
