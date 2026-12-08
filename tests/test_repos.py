from src.app.db.repos.assignment_repo import AssignmentRepo
from tests.conftest import add_player, make_game


async def test_get_giver_player(session):
    game = await make_game(session)
    p1, p2, p3 = [await add_player(session, game, tg) for tg in (1, 2, 3)]
    repo = AssignmentRepo(session)

    assert await repo.get_giver_player(game.id, p2.id) is None

    await repo.save_assignments(game.id, [(p1.id, p2.id), (p2.id, p3.id), (p3.id, p1.id)])
    giver = await repo.get_giver_player(game.id, p2.id)
    assert giver.id == p1.id
