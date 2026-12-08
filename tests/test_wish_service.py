from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.db.repos.wish_repo import WishRepo
from src.app.services.assignment_service import AssignmentService
from src.app.services.player_service import MAX_WISH_LEN, MAX_WISHES, PlayerService
from tests.conftest import FakeBot, add_player, make_game

OWNER = 100


async def _texts(session, player_id):
    return [w.text for w in await WishRepo(session).list_for_player(player_id)]


async def test_limits():
    assert (MAX_WISHES, MAX_WISH_LEN) == (20, 1000)


async def test_add_wishes_splits_lines_skips_blank(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)

    res = await PlayerService(session).add_wishes(game.id, 1, "носки\n\n  https://ozon.ru/t/1  \n лего ")

    assert res.ok and res.game_id == game.id
    assert [w.text for w in res.wishes] == ["носки", "https://ozon.ru/t/1", "лего"]
    assert await _texts(session, p.id) == ["носки", "https://ozon.ru/t/1", "лего"]


async def test_add_wishes_appends(session):
    game = await make_game(session)
    await add_player(session, game, 1)
    serv = PlayerService(session)

    await serv.add_wishes(game.id, 1, "a")
    res = await serv.add_wishes(game.id, 1, "b\nc")

    assert [w.text for w in res.wishes] == ["a", "b", "c"]


async def test_add_wishes_empty(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)

    res = await PlayerService(session).add_wishes(game.id, 1, "  \n ")

    assert not res.ok and res.reason == "empty"
    assert await _texts(session, p.id) == []


async def test_add_wishes_too_long_adds_nothing(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    serv = PlayerService(session)

    res = await serv.add_wishes(game.id, 1, "ok\n" + "x" * 1001)
    assert not res.ok and res.reason == "too_long"
    assert await _texts(session, p.id) == []

    assert (await serv.add_wishes(game.id, 1, "x" * 1000)).ok


async def test_add_wishes_limit(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    serv = PlayerService(session)
    await serv.add_wishes(game.id, 1, "\n".join(f"w{i}" for i in range(19)))

    res = await serv.add_wishes(game.id, 1, "a\nb")
    assert not res.ok and res.reason == "too_many"
    assert len(await _texts(session, p.id)) == 19

    res = await serv.add_wishes(game.id, 1, "a")
    assert res.ok and len(res.wishes) == 20


async def test_remove_wish_own_and_foreign(session):
    game = await make_game(session)
    p1 = await add_player(session, game, 1)
    await add_player(session, game, 2)
    serv = PlayerService(session)
    mine = (await serv.add_wishes(game.id, 1, "a\nb")).wishes
    theirs = (await serv.add_wishes(game.id, 2, "чужое")).wishes

    res = await serv.remove_wish(1, mine[0].id)
    assert res.ok and res.game_id == game.id
    assert [w.text for w in res.wishes] == ["b"]

    foreign = await serv.remove_wish(1, theirs[0].id)
    assert not foreign.ok and foreign.reason == "not_found"
    assert await _texts(session, theirs[0].player_id) == ["чужое"]

    gone = await serv.remove_wish(1, mine[0].id)
    assert not gone.ok and gone.reason == "not_found"
    assert await _texts(session, p1.id) == ["b"]


async def test_not_joined(session):
    game = await make_game(session)
    serv = PlayerService(session)

    assert (await serv.get_wishes(game.id, 999)).reason == "not_joined"
    assert (await serv.add_wishes(game.id, 999, "a")).reason == "not_joined"


async def test_get_wishes(session):
    game = await make_game(session)
    await add_player(session, game, 1)
    serv = PlayerService(session)
    await serv.add_wishes(game.id, 1, "a\nb")

    res = await serv.get_wishes(game.id, 1)
    assert res.ok and res.game_id == game.id and [w.text for w in res.wishes] == ["a", "b"]


async def test_notify_santa_after_draw(session):
    game = await make_game(session, owner_id=OWNER)
    players = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    serv = PlayerService(session)
    await serv.add_wishes(game.id, 2, "лего\n<носки>")

    before_draw = FakeBot()
    assert await serv.notify_santa(before_draw, game.id, 2) is False
    assert before_draw.sent == []

    await AssignmentService(session).draw_and_notify(FakeBot(), game.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game.id, players[1].id)

    bot = FakeBot()
    assert await serv.notify_santa(bot, game.id, 2) is True
    assert len(bot.sent) == 1
    chat_id, text = bot.sent[0]
    assert chat_id == giver.tg_id
    assert "1. лего\n2. &lt;носки&gt;" in text

    blocked = FakeBot(fail_for={giver.tg_id})
    assert await serv.notify_santa(blocked, game.id, 2) is False


async def test_join_insert_race_returns_already_joined_without_crash(session, monkeypatch):
    """Прекчек прошёл, но параллельный запрос успел вставить игрока раньше (IntegrityError)."""
    from src.app.services.player_service import JoinPrecheckResult

    game = await make_game(session)
    await add_player(session, game, 1)
    serv = PlayerService(session)

    async def precheck_passed(code, tg_id, require_collecting=True):
        return JoinPrecheckResult(ok=True, reason="ok", game=game)

    monkeypatch.setattr(serv, "precheck_join_by_code", precheck_passed)
    res = await serv.join_game_by_code(game.code, 1, "Ваня")

    assert not res.ok and res.reason == "already_joined"
    assert res.game.name == "Игра"


async def test_add_wishes_total_cap(session):
    from src.app.services.player_service import MAX_WISHES_TOTAL_LEN

    assert MAX_WISHES_TOTAL_LEN == 3000
    game = await make_game(session)
    p = await add_player(session, game, 1)
    serv = PlayerService(session)

    assert (await serv.add_wishes(game.id, 1, "\n".join(["a" * 1000] * 3))).ok

    res = await serv.add_wishes(game.id, 1, "b")
    assert not res.ok and res.reason == "too_long_total"
    assert len(await _texts(session, p.id)) == 3
