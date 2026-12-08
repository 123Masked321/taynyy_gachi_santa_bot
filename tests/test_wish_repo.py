from src.app.db.repos.player_repo import PlayerRepo
from src.app.db.repos.wish_repo import WishRepo
from tests.conftest import add_player, make_game


async def test_add_many_and_list_in_order(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    repo = WishRepo(session)

    await repo.add_many(p.id, ["a", "b"])
    await repo.add_many(p.id, ["c"])

    assert [w.text for w in await repo.list_for_player(p.id)] == ["a", "b", "c"]
    assert await repo.count_for_player(p.id) == 3


async def test_delete(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    repo = WishRepo(session)
    await repo.add_many(p.id, ["a", "b", "c"])
    second = (await repo.list_for_player(p.id))[1]

    await repo.delete(second.id)

    assert [w.text for w in await repo.list_for_player(p.id)] == ["a", "c"]
    assert await repo.get(second.id) is None


async def test_wishes_deleted_with_player(session):
    game = await make_game(session)
    p = await add_player(session, game, 1)
    repo = WishRepo(session)
    await repo.add_many(p.id, ["a"])

    await PlayerRepo(session).remove_participant(game.id, 1)

    assert await repo.list_for_player(p.id) == []
