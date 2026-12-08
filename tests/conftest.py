from __future__ import annotations

from types import SimpleNamespace

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.app.db.models import Base, Game, Player


@pytest.fixture
async def session() -> AsyncSession:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )

    # В SQLite внешние ключи (и ON DELETE CASCADE) выключены по умолчанию.
    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    maker = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with maker() as s:
        yield s
    await engine.dispose()


async def make_game(session: AsyncSession, *, owner_id: int = 100, status: str = "open") -> Game:
    game = Game(name="Игра", money="1000", code=f"CODE{owner_id}{status}", status=status, owner_id=owner_id)
    session.add(game)
    await session.commit()
    return game


async def add_player(session: AsyncSession, game: Game, tg_id: int, name: str | None = None) -> Player:
    player = Player(game_id=game.id, tg_id=tg_id, name=name or f"p{tg_id}", username=f"user{tg_id}")
    session.add(player)
    await session.commit()
    return player


class FakeBot:
    """Записывает отправленные сообщения; для chat_id из fail_for имитирует блокировку бота."""

    def __init__(self, fail_for: set[int] | None = None, username: str = "test_santa_bot") -> None:
        self.sent: list[tuple[int, str]] = []
        self.fail_for = fail_for or set()
        self.username = username

    async def me(self) -> SimpleNamespace:
        return SimpleNamespace(username=self.username)

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        if chat_id in self.fail_for:
            raise RuntimeError("bot was blocked by the user")
        self.sent.append((chat_id, text))


class FakeMessage:
    def __init__(self, text: str | None, user_id: int = 1, entities: list | None = None) -> None:
        self.text = text
        self.entities = entities
        self.markups: list = []
        self.edited_markup = False
        self.from_user = SimpleNamespace(id=user_id, full_name=f"User {user_id}", username=f"u{user_id}")
        self.bot = FakeBot()
        self.answers: list[str] = []
        self.edited_texts: list[str] = []

    async def answer(self, text: str, **kwargs) -> None:
        self.answers.append(text)
        self.markups.append(kwargs.get("reply_markup"))

    async def edit_text(self, text: str, **kwargs) -> None:
        self.edited_texts.append(text)
        self.markups.append(kwargs.get("reply_markup"))

    async def edit_reply_markup(self, reply_markup=None, **kwargs) -> None:
        self.edited_markup = True
        self.markups.append(reply_markup)


class FakeCallback:
    def __init__(self, data: str, user_id: int = 1) -> None:
        self.data = data
        self.from_user = SimpleNamespace(id=user_id, full_name=f"User {user_id}", username=f"u{user_id}")
        self.message = FakeMessage(None, user_id)
        self.bot = self.message.bot
        self.alerts: list[str] = []
        self.answered = False

    async def answer(self, text: str | None = None, show_alert: bool = False, **kwargs) -> None:
        self.answered = True
        if text:
            self.alerts.append(text)


@pytest.fixture
def state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=1, user_id=1))
