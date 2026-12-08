from src.app.services.game_service import GameService
from tests.conftest import add_player, make_game


async def test_list_my_games_union_without_duplicates_newest_first(session):
    owned = await make_game(session, owner_id=1)
    owned_and_joined = await make_game(session, owner_id=1, status="locked")
    await add_player(session, owned_and_joined, 1)
    joined = await make_game(session, owner_id=2)
    await add_player(session, joined, 1)
    await make_game(session, owner_id=3)  # чужая игра

    games = await GameService(session).list_my_games(1)

    assert [g.id for g in games] == [joined.id, owned_and_joined.id, owned.id]


async def test_list_my_games_empty(session):
    await make_game(session, owner_id=3)
    assert await GameService(session).list_my_games(1) == []


async def test_viewer_roles(session):
    game = await make_game(session, owner_id=100)
    await add_player(session, game, 1)
    serv = GameService(session)

    assert await serv.viewer_roles(game.id, 100) == (True, False)
    assert await serv.viewer_roles(game.id, 1) == (False, True)
    await add_player(session, game, 100)
    assert await serv.viewer_roles(game.id, 100) == (True, True)
    assert await serv.viewer_roles(game.id, 999) is None
    assert await serv.viewer_roles(424242, 1) is None


async def test_create_game_with_description(session):
    serv = GameService(session)

    game = await serv.create_game("Офис", "1000", 100, description="  28.12, переговорка  ")
    assert game.description == "28.12, переговорка"

    blank = await serv.create_game("Друзья", "500", 100, description="   ")
    assert blank.description is None


async def test_set_description_owner_only(session):
    game = await make_game(session, owner_id=100)
    await add_player(session, game, 1)
    serv = GameService(session)

    assert await serv.set_description(game.id, 100, "обмен 28.12") == "ok"
    assert await serv.set_description(game.id, 1, "взлом") == "forbidden"
    assert await serv.set_description(game.id, 999, "взлом") == "forbidden"
    assert await serv.set_description(424242, 100, "x") == "not_found"
    assert (await serv.get_game_info_by_id(game.id)).description == "обмен 28.12"


async def test_set_description_limits(session):
    from src.app.services.game_service import MAX_DESCRIPTION_LEN

    assert MAX_DESCRIPTION_LEN == 1000
    game = await make_game(session, owner_id=100)
    serv = GameService(session)

    assert await serv.set_description(game.id, 100, "a" * 1000) == "ok"
    assert await serv.set_description(game.id, 100, "b" * 1001) == "too_long"
    assert (await serv.get_game_info_by_id(game.id)).description == "a" * 1000

    assert await serv.set_description(game.id, 100, None) == "ok"
    assert (await serv.get_game_info_by_id(game.id)).description is None
    assert await serv.set_description(game.id, 100, "   ") == "ok"
    assert (await serv.get_game_info_by_id(game.id)).description is None


async def test_owner_join_open_and_locked(session):
    from src.app.services.player_service import PlayerService

    for status in ("open", "locked"):
        game = await make_game(session, owner_id=100, status=status)
        res = await PlayerService(session).owner_join(game.id, 100, "Создатель", "boss")
        assert res.ok and res.game.id == game.id and res.player.name == "Создатель"
        assert await GameService(session).viewer_roles(game.id, 100) == (True, True)


async def test_owner_join_refusals(session):
    from src.app.services.player_service import PlayerService

    serv = PlayerService(session)
    game = await make_game(session, owner_id=100)
    assert (await serv.owner_join(game.id, 1, "чужой")).reason == "forbidden"
    assert (await serv.owner_join(424242, 100, "x")).reason == "not_found"

    assert (await serv.owner_join(game.id, 100, "я")).ok
    assert (await serv.owner_join(game.id, 100, "я снова")).reason == "already_joined"

    drawn = await make_game(session, owner_id=100, status="drawn")
    assert (await serv.owner_join(drawn.id, 100, "я")).reason == "drawn"


async def test_set_money(session):
    from src.app.services.game_service import MAX_MONEY_LEN

    assert MAX_MONEY_LEN == 100
    game = await make_game(session, owner_id=100)
    await add_player(session, game, 1)
    serv = GameService(session)

    assert await serv.set_money(game.id, 100, "  до 50$  ") == "ok"
    assert (await serv.get_game_info_by_id(game.id)).money == "до 50$"

    assert await serv.set_money(game.id, 1, "1") == "forbidden"
    assert await serv.set_money(424242, 100, "1") == "not_found"
    assert await serv.set_money(game.id, 100, "   ") == "empty"
    assert await serv.set_money(game.id, 100, "x" * 101) == "too_long"
    assert (await serv.get_game_info_by_id(game.id)).money == "до 50$"


async def test_set_money_locked_ok_drawn_refused(session):
    serv = GameService(session)
    locked = await make_game(session, owner_id=100, status="locked")
    assert await serv.set_money(locked.id, 100, "200") == "ok"

    drawn = await make_game(session, owner_id=100, status="drawn")
    assert await serv.set_money(drawn.id, 100, "200") == "drawn"
    assert (await serv.get_game_info_by_id(drawn.id)).money == "1000"
