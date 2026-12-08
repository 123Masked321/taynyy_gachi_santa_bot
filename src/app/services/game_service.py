from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.app.db.models import Game
from src.app.db.repos.game_repo import GameRepo
from src.app.db.repos.player_repo import PlayerRepo
from src.app.utils.code import generate_game_code

STATUS_OPEN = "open"
STATUS_LOCKED = "locked"
STATUS_DRAWN = "drawn"

MAX_DESCRIPTION_LEN = 1000
MAX_MONEY_LEN = 100


@dataclass(frozen=True)
class GameInfoDTO:
    id: int
    name: str
    code: str
    status: str
    participants: int
    money: str
    owner_id: int
    description: str | None = None


def _clean_description(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


class GameService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_game(
        self, game_name: str, money: str, owner_id: int, description: str | None = None
    ) -> Game:
        game_repo = GameRepo(self.session)

        game_code = generate_game_code(8)
        game = await game_repo.create_game(
            game_name, money, game_code, owner_id, description=_clean_description(description)
        )
        return game

    async def set_money(self, game_id: int, tg_id: int, text: str | None) -> str:
        """Бюджет меняет только создатель и только до жеребьёвки (Санты получают его в письме)."""
        reason, game = await self._get_owned_game(game_id, tg_id)
        if not game:
            return reason
        if game.status == STATUS_DRAWN:
            return "drawn"
        money = (text or "").strip()
        if not money:
            return "empty"
        if len(money) > MAX_MONEY_LEN:
            return "too_long"
        await GameRepo(self.session).set_money(game_id, money)
        return "ok"

    async def set_description(self, game_id: int, tg_id: int, text: str | None) -> str:
        """Менять описание может только создатель. None/пустое — удалить описание."""
        reason, game = await self._get_owned_game(game_id, tg_id)
        if not game:
            return reason
        description = _clean_description(text)
        if description and len(description) > MAX_DESCRIPTION_LEN:
            return "too_long"
        await GameRepo(self.session).set_description(game_id, description)
        return "ok"

    async def list_my_games(self, tg_id: int) -> list[Game]:
        """Созданные и те, где участвую, — без дублей, новые сверху."""
        game_repo = GameRepo(self.session)
        games = {g.id: g for g in await game_repo.list_games_by_admin(tg_id)}
        games.update({g.id: g for g in await game_repo.list_games_by_player(tg_id)})
        return sorted(games.values(), key=lambda g: g.id, reverse=True)

    async def viewer_roles(self, game_id: int, tg_id: int) -> tuple[bool, bool] | None:
        """(создатель, участник) для зрителя; None — игры нет или зритель ни то ни другое."""
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return None
        is_owner = game.owner_id == tg_id
        is_participant = await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id) is not None
        if not (is_owner or is_participant):
            return None
        return is_owner, is_participant

    async def get_game_info_by_id(self, game_id: int) -> GameInfoDTO | None:
        game_repo = GameRepo(self.session)

        game = await game_repo.get_game_by_id(game_id)
        if not game:
            return None

        cnt = await game_repo.count_participants(game.id)

        return GameInfoDTO(
            id=game.id,
            name=game.name,
            code=game.code,
            status=game.status,
            participants=cnt,
            money=game.money,
            owner_id=game.owner_id,
            description=game.description,
        )

    async def can_view(self, game_id: int, tg_id: int) -> bool:
        """Игру видят только её владелец и её участники."""
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return False
        if game.owner_id == tg_id:
            return True
        return await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id) is not None

    async def _get_owned_game(self, game_id: int, tg_id: int) -> tuple[str, Game | None]:
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return "not_found", None
        if game.owner_id != tg_id:
            return "forbidden", None
        return "ok", game

    async def lock_game(self, game_id: int, tg_id: int) -> str:
        reason, game = await self._get_owned_game(game_id, tg_id)
        if not game:
            return reason
        if game.status == STATUS_DRAWN:
            return "drawn"
        await GameRepo(self.session).set_game_status(game_id, STATUS_LOCKED)
        return "ok"

    async def open_game(self, game_id: int, tg_id: int) -> str:
        reason, game = await self._get_owned_game(game_id, tg_id)
        if not game:
            return reason
        if game.status == STATUS_DRAWN:
            return "drawn"
        await GameRepo(self.session).set_game_status(game_id, STATUS_OPEN)
        return "ok"

    async def drop_game(self, game_id: int, tg_id: int) -> str:
        reason, game = await self._get_owned_game(game_id, tg_id)
        if not game:
            return reason
        await GameRepo(self.session).delete_game(game_id)
        return "ok"
