from src.app.bot.handlers.game import invite_cb
from src.app.services.game_service import GameService
from tests.conftest import FakeCallback, add_player, make_game

OWNER = 100


async def test_participant_gets_invite_message(session):
    game = await make_game(session, owner_id=OWNER)
    await add_player(session, game, 1)
    await GameService(session).set_description(game.id, OWNER, "обмен 28.12")
    cb = FakeCallback(f"invite_{game.id}", user_id=1)
    cb.bot.username = "my_santa_bot"

    await invite_cb(cb, session)

    text = cb.message.answers[-1]
    assert text.startswith("🎅 Зову тебя в Тайного Санту!")
    assert "📝 обмен 28.12" in text
    assert text.endswith(f"https://t.me/my_santa_bot?start={game.code}")
    share = cb.message.markups[-1].inline_keyboard[0][0]
    assert share.text == "📤 Отправить друзьям" and share.url.startswith("https://t.me/share/url?")
    assert cb.answered


async def test_invite_stranger(session):
    game = await make_game(session, owner_id=OWNER)
    cb = FakeCallback(f"invite_{game.id}", user_id=999)

    await invite_cb(cb, session)

    assert cb.alerts == ["Игра не найдена"]
    assert cb.message.answers == []


async def test_invite_when_set_closed(session):
    game = await make_game(session, owner_id=OWNER, status="locked")
    cb = FakeCallback(f"invite_{game.id}", user_id=OWNER)

    await invite_cb(cb, session)

    assert cb.alerts == ["Набор закрыт — приглашать некого"]
    assert cb.message.answers == []
