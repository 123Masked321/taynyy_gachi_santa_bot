from src.app.bot.handlers.game import NewGame, create_new_game, render_game_screen
from tests.conftest import FakeCallback, FakeMessage, add_player, make_game


def callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []


async def test_created_game_points_to_invite_button(session, state):
    await state.set_state(NewGame.processing_description)
    await state.update_data(name="Офис", money="1000")
    msg = FakeMessage("1000", user_id=100)

    await create_new_game(msg, state, session)

    assert msg.answers[-1].startswith("🎉 Игра создана! Чтобы позвать участников, жми «📨 Приглашение» 👇")
    assert "https://t.me/" not in msg.answers[-1]
    assert any(c.startswith("invite_") for c in callbacks(msg.markups[-1]))


async def test_game_screen_has_no_link(session):
    game = await make_game(session)
    await add_player(session, game, 1)
    cb = FakeCallback(f"game_{game.id}")

    await render_game_screen(cb, session, game_id=game.id)

    assert "https://t.me/" not in cb.message.edited_texts[-1]
    assert game.code in cb.message.edited_texts[-1]
    assert f"invite_{game.id}" in callbacks(cb.message.markups[-1])
