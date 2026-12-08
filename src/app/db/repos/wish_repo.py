from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.db.models import Wish


class WishRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_for_player(self, player_id: int) -> list[Wish]:
        res = await self.session.execute(
            select(Wish).where(Wish.player_id == player_id).order_by(Wish.id.asc())
        )
        return list(res.scalars().all())

    async def count_for_player(self, player_id: int) -> int:
        res = await self.session.execute(select(func.count(Wish.id)).where(Wish.player_id == player_id))
        return int(res.scalar_one())

    async def add_many(self, player_id: int, texts: list[str]) -> None:
        self.session.add_all([Wish(player_id=player_id, text=t) for t in texts])
        await self.session.commit()

    async def get(self, wish_id: int) -> Wish | None:
        res = await self.session.execute(select(Wish).where(Wish.id == wish_id))
        return res.scalar_one_or_none()

    async def delete(self, wish_id: int) -> None:
        await self.session.execute(delete(Wish).where(Wish.id == wish_id))
        await self.session.commit()
