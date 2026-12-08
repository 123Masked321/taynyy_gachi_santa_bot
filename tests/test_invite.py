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
    assert share.text == "📤 Отправить друзьям" and share.switch_inline_query == game.code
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


class FakeInlineQuery:
    def __init__(self, query: str, user_id: int = 1) -> None:
        from types import SimpleNamespace

        from tests.conftest import FakeBot

        self.query = query
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = FakeBot(username="my_santa_bot")
        self.results: list | None = None
        self.kwargs: dict = {}

    async def answer(self, results, **kwargs) -> None:
        self.results = list(results)
        self.kwargs = kwargs


async def test_inline_query_returns_full_invite_card(session):
    from src.app.bot.handlers.game import invite_inline_query

    game = await make_game(session, owner_id=OWNER)
    await GameService(session).set_description(game.id, OWNER, "о" * 1000)
    query = FakeInlineQuery(f"  {game.code} ", user_id=999)

    await invite_inline_query(query, session)

    assert len(query.results) == 1
    result = query.results[0]
    assert result.title == "🎅 Пригласить в «Игра»"
    assert "о" * 1000 in result.input_message_content.message_text
    assert result.input_message_content.parse_mode == "HTML"
    join = result.reply_markup.inline_keyboard[0][0]
    assert join.url == f"https://t.me/my_santa_bot?start={game.code}"
    assert query.kwargs.get("is_personal") is True and query.kwargs.get("cache_time") == 0


async def test_inline_query_closed_or_unknown_game(session):
    from src.app.bot.handlers.game import invite_inline_query

    locked = await make_game(session, owner_id=OWNER, status="locked")
    for text in (locked.code, "NOPE1234", ""):
        query = FakeInlineQuery(text)
        await invite_inline_query(query, session)
        assert query.results == [], text
