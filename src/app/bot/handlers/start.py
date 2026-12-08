from html import escape

from aiogram import Router, F
from aiogram.filters import CommandStart, Command, StateFilter
from aiogram.filters.command import CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.bot.handlers.game import finish_wish_session, send_games_list
from src.app.bot.keyboards import wish_screen_keyboard
from src.app.bot.messages import join_intro_text, welcome_text, wish_screen_text
from src.app.bot.states import StartRegistration, WishInput
from src.app.services.player_service import PlayerService

start_router = Router()

PLAIN_TEXT = F.text & ~F.text.startswith("/")

MAX_PLAYER_NAME_LEN = 64


def default_name(message: Message) -> str:
    return (message.from_user.full_name or "Санта").strip()[:MAX_PLAYER_NAME_LEN]


async def ask_name_for_join(message: Message, state: FSMContext, code: str, game) -> None:
    await state.clear()
    await state.update_data(join_code=code.strip())

    await message.answer(
        f"{join_intro_text(game.name, game.description)}\n\n"
        f"Введи как ты будешь подписан:\n"
        f"По умолчанию (отправь «-»): {escape(default_name(message))}\n"
    )
    await state.set_state(StartRegistration.waiting_name)


async def reply_join_refusal(message: Message, reason: str, game_name: str | None) -> None:
    name = escape(game_name or "")
    if reason == "not_found":
        await message.answer("Не нашёл игру по этому коду 😕")
    elif reason == "closed":
        await message.answer(f"В игру «{name}» уже нельзя вступить.")
    elif reason == "already_joined":
        await message.answer(f"Ты уже в игре «{name}»\nИнформация про группы: /groups")
    else:
        await message.answer("Не получилось вступить в игру")


async def precheck_and_ask_name(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    code: str,
) -> None:
    code = (code or "").strip()
    if not code:
        await state.clear()
        await message.answer("Используй: /join КОД")
        return

    player_serv = PlayerService(session)
    chk = await player_serv.precheck_join_by_code(
        code=code,
        tg_id=message.from_user.id,
        require_collecting=True,
    )

    if not chk.ok:
        await state.clear()
        await reply_join_refusal(message, chk.reason, chk.game.name if chk.game else None)
        return

    await ask_name_for_join(message, state, code, chk.game)


@start_router.message(CommandStart())
async def start(message: Message, state: FSMContext, command: CommandObject, session: AsyncSession) -> None:
    await finish_wish_session(message, state, session)
    await state.clear()
    if not command.args:
        # Приветствие и сразу кнопки со всеми моими играми.
        await send_games_list(message, session, auto_open=False, prefix=f"{welcome_text()}\n")
        return

    await message.answer(welcome_text())
    await precheck_and_ask_name(message, state, session, command.args)


@start_router.message(Command("join"))
async def join_cmd(message: Message, state: FSMContext, command: CommandObject, session: AsyncSession) -> None:
    await finish_wish_session(message, state, session)
    await state.clear()
    await precheck_and_ask_name(message, state, session, command.args or "")


@start_router.message(PLAIN_TEXT, StateFilter(StartRegistration.waiting_name))
async def finish_join(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    code: str = (data.get("join_code") or "").strip()
    owner_game_id = data.get("owner_game_id")  # создатель вступает кнопкой «➕ Участвовать»

    name_raw = (message.text or "").strip()
    if name_raw in {"", "-"}:
        name = default_name(message)
    elif len(name_raw) > MAX_PLAYER_NAME_LEN:
        await message.answer(f"Слишком длинно, максимум {MAX_PLAYER_NAME_LEN} символов. Попробуй ещё раз:")
        return
    else:
        name = name_raw

    serv = PlayerService(session)
    username = message.from_user.username or ""
    if owner_game_id:
        res = await serv.owner_join(owner_game_id, message.from_user.id, name, username)
    else:
        res = await serv.join_game_by_code(code=code, tg_id=message.from_user.id, name=name, username=username)
    if not res.ok:
        # Если имя отправили дважды, первый хендлер уже перевёл юзера в ввод
        # пожеланий — его состояние не трогаем.
        if await state.get_state() == StartRegistration.waiting_name.state:
            await state.clear()
        await reply_join_refusal(message, res.reason, res.game.name if res.game else None)
        return

    await state.clear()
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=res.game.id, changed_games=[])
    await message.answer(
        f"✅ Ты в игре «{escape(res.game.name)}»! Когда организатор проведёт жеребьёвку, "
        f"я тайно пришлю имя твоего получателя 🤫\n\n"
        f"Что хочешь получить?\n{wish_screen_text([])}",
        reply_markup=wish_screen_keyboard([], res.game.id),
    )
