from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.services.assignment_service import AssignmentService
from src.app.services.player_service import PlayerService
from tests.conftest import FakeBot, add_player, make_game

OWNER = 100


async def test_draw_dm_contains_wishes(session):
    game = await make_game(session, owner_id=OWNER)
    p1, p2, p3 = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    await PlayerService(session).add_wishes(game.id, p2.tg_id, "книга & носки\nлего")
    bot = FakeBot()

    res = await AssignmentService(session).draw_and_notify(bot, game.id, OWNER)

    assert res.ok and res.delivered == 3
    giver = await AssignmentRepo(session).get_giver_player(game.id, p2.id)
    assert "1. книга &amp; носки\n2. лего" in dict(bot.sent)[giver.tg_id]
    others = [t for chat, t in bot.sent if chat != giver.tg_id]
    assert all("🎁 Пожеланий нет" in t for t in others)


async def test_get_my_receiver_returns_wishes(session):
    game = await make_game(session, owner_id=OWNER)
    p1, p2, p3 = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    await PlayerService(session).add_wishes(game.id, p2.tg_id, "лего\nноски")
    serv = AssignmentService(session)
    await serv.draw_and_notify(FakeBot(), game.id, OWNER)
    giver = await AssignmentRepo(session).get_giver_player(game.id, p2.id)

    res = await serv.get_my_receiver(game.id, giver.tg_id)

    assert res.ok and res.receiver_name == p2.name and res.receiver_wishes == ("лего", "носки")
