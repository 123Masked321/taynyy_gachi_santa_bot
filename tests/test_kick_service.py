from src.app.db.repos.player_repo import PlayerRepo
from src.app.db.repos.wish_repo import WishRepo
from src.app.services.player_service import PlayerService
from tests.conftest import add_player, make_game

OWNER = 100


async def test_kick_players_owner_only(session):
    game = await make_game(session, owner_id=OWNER)
    p1 = await add_player(session, game, 1)

    reason, kicked = await PlayerService(session).kick_players(game.id, 1, [p1.id])

    assert reason == "forbidden" and kicked == []
    assert await PlayerRepo(session).get_player_by_tg(game.id, 1) is not None
    assert (await PlayerService(session).kick_players(424242, OWNER, [p1.id]))[0] == "not_found"


async def test_kick_players_drawn_refused(session):
    game = await make_game(session, owner_id=OWNER, status="drawn")
    p1 = await add_player(session, game, 1)

    reason, kicked = await PlayerService(session).kick_players(game.id, OWNER, [p1.id])

    assert reason == "drawn" and kicked == []
    assert await PlayerRepo(session).get_player_by_tg(game.id, 1) is not None


async def test_kick_skips_owner_and_missing(session):
    game = await make_game(session, owner_id=OWNER)
    owner_player = await add_player(session, game, OWNER)
    p1 = await add_player(session, game, 1)
    p2 = await add_player(session, game, 2)
    other_game = await make_game(session, owner_id=200)
    foreign = await add_player(session, other_game, 3)

    reason, kicked = await PlayerService(session).kick_players(
        game.id, OWNER, [owner_player.id, p1.id, p2.id, 99999, foreign.id]
    )

    assert reason == "ok"
    assert sorted(p.tg_id for p in kicked) == [1, 2]
    assert [p.tg_id for p in await PlayerRepo(session).list_participants(game.id)] == [OWNER]
    assert await PlayerRepo(session).get_player_by_tg(other_game.id, 3) is not None


async def test_kick_deletes_wishes(session):
    game = await make_game(session, owner_id=OWNER)
    p1 = await add_player(session, game, 1)
    await PlayerService(session).add_wishes(game.id, 1, "лего")

    await PlayerService(session).kick_players(game.id, OWNER, [p1.id])

    assert await WishRepo(session).list_for_player(p1.id) == []
