from dataclasses import dataclass

from aiogram import Bot
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.bot.messages import wish_updated_text
from src.app.db.models import Game, Player, Wish
from src.app.db.repos.assignment_repo import AssignmentRepo
from src.app.db.repos.game_repo import GameRepo
from src.app.db.repos.player_repo import PlayerRepo
from src.app.db.repos.wish_repo import WishRepo
from src.app.services.game_service import STATUS_DRAWN, STATUS_OPEN

MAX_WISHES = 20
MAX_WISH_LEN = 1000
MAX_WISHES_TOTAL_LEN = 3000


@dataclass(frozen=True)
class WishListResult:
    ok: bool
    reason: str
    game_id: int | None = None
    wishes: tuple[Wish, ...] = ()


@dataclass(frozen=True)
class JoinPrecheckResult:
    ok: bool
    reason: str
    game: Game | None = None


@dataclass(frozen=True)
class JoinResult:
    ok: bool
    reason: str
    game: Game | None = None
    player: Player | None = None


class PlayerService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def precheck_join_by_code(
            self,
            code: str,
            tg_id: int,
            require_collecting: bool = True,
    ) -> JoinPrecheckResult:
        game_repo = GameRepo(self.session)
        player_repo = PlayerRepo(self.session)

        game = await game_repo.get_game_by_code(code)
        if not game:
            return JoinPrecheckResult(ok=False, reason="not_found", game=None)

        if require_collecting and game.status != STATUS_OPEN:
            return JoinPrecheckResult(ok=False, reason="closed", game=game)

        existing = await player_repo.get_player_by_tg(game.id, tg_id)
        if existing:
            return JoinPrecheckResult(ok=False, reason="already_joined", game=game)

        return JoinPrecheckResult(ok=True, reason="ok", game=game)

    async def join_game_by_code(
            self,
            code: str,
            tg_id: int,
            name: str,
            username: str = ""
    ) -> JoinResult:
        # Пока человек вводил имя, игру могли закрыть/удалить — проверяем заново.
        chk = await self.precheck_join_by_code(code, tg_id, require_collecting=True)
        if not chk.ok:
            return JoinResult(ok=False, reason=chk.reason, game=chk.game)

        game_id = chk.game.id
        try:
            created = await PlayerRepo(self.session).add_participant(
                game_id=game_id,
                tg_id=tg_id,
                name=name,
                username=username or "",
            )
        except IntegrityError:
            # Двойное нажатие / параллельное вступление. Rollback протушил объекты
            # сессии, поэтому игру читаем заново.
            game = await GameRepo(self.session).get_game_by_id(game_id)
            return JoinResult(ok=False, reason="already_joined", game=game)

        return JoinResult(ok=True, reason="ok", game=chk.game, player=created)

    async def owner_join(self, game_id: int, tg_id: int, name: str, username: str = "") -> JoinResult:
        """Создатель вступает в свою игру кнопкой — и при закрытом наборе, но не после жеребьёвки."""
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return JoinResult(ok=False, reason="not_found")
        if game.owner_id != tg_id:
            return JoinResult(ok=False, reason="forbidden", game=game)
        if game.status == STATUS_DRAWN:
            return JoinResult(ok=False, reason="drawn", game=game)
        if await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id):
            return JoinResult(ok=False, reason="already_joined", game=game)

        try:
            created = await PlayerRepo(self.session).add_participant(
                game_id=game_id, tg_id=tg_id, name=name, username=username or ""
            )
        except IntegrityError:
            # Двойная отправка имени: rollback протушил объекты сессии — читаем игру заново.
            game = await GameRepo(self.session).get_game_by_id(game_id)
            return JoinResult(ok=False, reason="already_joined", game=game)
        return JoinResult(ok=True, reason="ok", game=game, player=created)

    async def kick_players(self, game_id: int, tg_id: int, player_ids: list[int]) -> tuple[str, list[Player]]:
        """Создатель выгоняет участников до жеребьёвки. Себя не выгоняет; кого уже нет — пропускаем."""
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return "not_found", []
        if game.owner_id != tg_id:
            return "forbidden", []
        if game.status == STATUS_DRAWN:
            return "drawn", []
        repo = PlayerRepo(self.session)
        owner_player = await repo.get_player_by_tg(game_id, tg_id)
        ids = [pid for pid in player_ids if not owner_player or pid != owner_player.id]
        return "ok", await repo.remove_players(game_id, ids)

    async def leave_game(self, game_id: int, tg_id: int) -> str:
        game = await GameRepo(self.session).get_game_by_id(game_id)
        if not game:
            return "not_found"

        if game.status == STATUS_DRAWN:
            # Выход после жеребьёвки порвал бы цепочку дарителей.
            return "drawn"

        removed = await PlayerRepo(self.session).remove_participant(game_id, tg_id)
        return "ok" if removed else "not_joined"

    async def _wish_list(self, player: Player) -> WishListResult:
        wishes = await WishRepo(self.session).list_for_player(player.id)
        return WishListResult(ok=True, reason="ok", game_id=player.game_id, wishes=tuple(wishes))

    async def get_wishes(self, game_id: int, tg_id: int) -> WishListResult:
        player = await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id)
        if not player:
            return WishListResult(ok=False, reason="not_joined")
        return await self._wish_list(player)

    async def add_wishes(self, game_id: int, tg_id: int, text: str) -> WishListResult:
        """Каждая непустая строка — отдельный пункт. Нарушение лимита — не добавляем ничего."""
        player = await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id)
        if not player:
            return WishListResult(ok=False, reason="not_joined")

        items = [line.strip() for line in (text or "").splitlines() if line.strip()]
        if not items:
            return WishListResult(ok=False, reason="empty", game_id=game_id)
        if any(len(item) > MAX_WISH_LEN for item in items):
            return WishListResult(ok=False, reason="too_long", game_id=game_id)

        repo = WishRepo(self.session)
        existing = await repo.list_for_player(player.id)
        if len(existing) + len(items) > MAX_WISHES:
            return WishListResult(ok=False, reason="too_many", game_id=game_id)
        # Весь список должен влезать в одно сообщение Telegram (4096 символов) вместе с шапкой.
        if sum(len(w.text) for w in existing) + sum(len(i) for i in items) > MAX_WISHES_TOTAL_LEN:
            return WishListResult(ok=False, reason="too_long_total", game_id=game_id)

        await repo.add_many(player.id, items)
        return await self._wish_list(player)

    async def remove_wish(self, tg_id: int, wish_id: int) -> WishListResult:
        repo = WishRepo(self.session)
        wish = await repo.get(wish_id)
        player = await PlayerRepo(self.session).get_player_by_id(wish.player_id) if wish else None
        # Чужой и несуществующий пункт неотличимы: не раскрываем, что такой id есть.
        if not player or player.tg_id != tg_id:
            return WishListResult(ok=False, reason="not_found")

        await repo.delete(wish_id)
        return await self._wish_list(player)

    async def notify_santa(self, bot: Bot, game_id: int, tg_id: int) -> bool:
        """Шлёт Санте текущий список, если жеребьёвка уже была. True — уведомление доставлено."""
        game = await GameRepo(self.session).get_game_by_id(game_id)
        player = await PlayerRepo(self.session).get_player_by_tg(game_id, tg_id)
        if not game or not player or game.status != STATUS_DRAWN:
            return False

        giver = await AssignmentRepo(self.session).get_giver_player(game_id, player.id)
        if not giver:
            return False

        wishes = [w.text for w in await WishRepo(self.session).list_for_player(player.id)]
        try:
            await bot.send_message(giver.tg_id, wish_updated_text(game.name, wishes))
        except Exception:
            return False
        return True

    async def get_list_participants(self, game_id: int) -> list[Player]:
        repo = PlayerRepo(self.session)
        return await repo.list_participants(game_id)
