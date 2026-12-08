from collections.abc import Sequence
from html import escape

from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import (
    CallbackQuery,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)
from aiogram.utils.deep_linking import create_start_link
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.bot.keyboards import (
    back_keyboard,
    cancel_keyboard,
    confirm_keyboard,
    description_edit_keyboard,
    description_skip_keyboard,
    game_keyboard,
    games_back_keyboard,
    games_list_keyboard,
    invite_keyboard,
    join_keyboard,
    kick_prompt_keyboard,
    open_game_keyboard,
    participants_keyboard,
    wish_screen_keyboard,
)
from src.app.bot.messages import (
    description_prompt_text,
    game_info_text,
    games_list_text,
    invite_card_text,
    invite_text,
    join_intro_text,
    participants_text,
    receiver_text,
    wish_screen_text,
)
from src.app.bot.states import DescInput, KickInput, MoneyInput, StartRegistration, WishInput
from src.app.db.models import Game, Wish
from src.app.db.repos.game_repo import GameRepo
from src.app.db.repos.player_repo import PlayerRepo
from src.app.services.assignment_service import AssignmentService
from src.app.services.game_service import MAX_DESCRIPTION_LEN, MAX_MONEY_LEN, STATUS_DRAWN, STATUS_OPEN, GameService
from src.app.services.player_service import MAX_WISH_LEN, MAX_WISHES, MAX_WISHES_TOTAL_LEN, PlayerService
from src.app.utils.kick import parse_kick_numbers

game_router = Router()

# Обычный текст, а не команда: иначе /join, отправленный посреди диалога,
# записался бы как название игры.
PLAIN_TEXT = F.text & ~F.text.startswith("/")

MAX_NAME_LEN = 100

OWNER_ERRORS = {
    "not_found": "Игра не найдена",
    "forbidden": "Это может делать только админ игры",
    "drawn": "Подарки уже распределены — статус менять нельзя",
}


class NewGame(StatesGroup):
    processing_name = State()
    processing_money = State()
    processing_description = State()


def parse_game_id(callback: CallbackQuery) -> int | None:
    """'game_5' → 5. Хвост после номера (старые кнопки вида 'back_5_a') игнорируется."""
    try:
        return int(callback.data.split("_")[1])
    except (IndexError, ValueError, AttributeError):
        return None


# ---------- список игр и экран игры ----------

async def game_screen(bot, session: AsyncSession, game_id: int, tg_id: int) -> dict | None:
    """Текст и кнопки экрана игры по ролям зрителя; None — игры нет или она чужая."""
    serv = GameService(session)
    roles = await serv.viewer_roles(game_id, tg_id)
    dto = await serv.get_game_info_by_id(game_id) if roles else None
    if not dto:
        return None
    is_owner, is_participant = roles
    return {
        "text": game_info_text(dto),
        "reply_markup": game_keyboard(dto.id, is_owner=is_owner, is_participant=is_participant, status=dto.status),
        "disable_web_page_preview": True,
    }


async def render_game_screen(callback: CallbackQuery, session: AsyncSession, *, game_id: int) -> bool:
    """Превратить сообщение кнопки в экран игры."""
    screen = await game_screen(callback.bot, session, game_id, callback.from_user.id)
    if not screen:
        await callback.answer("Игра не найдена", show_alert=True)
        return False
    try:
        await callback.message.edit_text(**screen)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise
    return True


async def games_list(session: AsyncSession, tg_id: int, *, prefix: str = "") -> dict:
    games = await GameService(session).list_my_games(tg_id)
    return {
        "text": prefix + games_list_text(bool(games)),
        "reply_markup": games_list_keyboard(games, tg_id) if games else None,
    }


async def send_games_list(message: Message, session: AsyncSession, *, auto_open: bool, prefix: str = "") -> None:
    """Список моих игр новым сообщением; auto_open — единственную игру открыть сразу."""
    tg_id = message.from_user.id
    if auto_open:
        games = await GameService(session).list_my_games(tg_id)
        if len(games) == 1:
            screen = await game_screen(message.bot, session, games[0].id, tg_id)
            if screen:
                await message.answer(**screen)
                return
    await message.answer(**await games_list(session, tg_id, prefix=prefix))


@game_router.message(Command("groups"))
async def groups_cmd(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await finish_wish_session(message, state, session)
    await state.clear()
    await send_games_list(message, session, auto_open=True)


async def close_side_dialogs(event: Message | CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    """Уход на список игр / экран игры закрывает экран пожеланий (как «Готово») и ввод описания:
    иначе следующее случайное сообщение молча стало бы пожеланием или описанием."""
    await finish_wish_session(event, state, session)
    if await state.get_state() in (DescInput.waiting.state, KickInput.waiting.state, MoneyInput.waiting.state):
        await state.clear()


async def _edit_to_games_list(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await close_side_dialogs(callback, state, session)
    await callback.answer()
    try:
        await callback.message.edit_text(**await games_list(session, callback.from_user.id))
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise


@game_router.callback_query(F.data == "games")
async def games_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await _edit_to_games_list(callback, state, session)


# Старые сообщения с выбором роли («Админ» / «Участник») — просто открываем новый список.
@game_router.callback_query(F.data.startswith("role_"))
async def legacy_role_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await _edit_to_games_list(callback, state, session)


@game_router.callback_query(F.data.startswith("game_"))
async def game_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    # Ушёл с экрана пожеланий / ввода описания («Отмена» ведёт сюда) — закрываем их.
    await close_side_dialogs(callback, state, session)
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return
    if await render_game_screen(callback, session, game_id=game_id):
        await callback.answer()


@game_router.callback_query(F.data.startswith("back_"))
async def back_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await game_cb(callback, state, session)


@game_router.callback_query(F.data.startswith("invite_"))
async def invite_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    """Готовое сообщение-приглашение (название, бюджет, описание, ссылка) + «📤 Отправить друзьям»."""
    game_id = parse_game_id(callback)
    serv = GameService(session)
    if not game_id or not await serv.can_view(game_id, callback.from_user.id):
        await callback.answer("Игра не найдена", show_alert=True)
        return
    dto = await serv.get_game_info_by_id(game_id)
    if dto.status != STATUS_OPEN:
        await callback.answer("Набор закрыт — приглашать некого", show_alert=True)
        return

    link = await create_start_link(callback.bot, dto.code)
    await callback.answer()
    await callback.message.answer(
        invite_text(dto.name, dto.money, dto.description, link),
        reply_markup=invite_keyboard(dto.code),
    )


@game_router.inline_query()
async def invite_inline_query(inline_query: InlineQuery, session: AsyncSession) -> None:
    """«@бот КОД» в любом чате → карточка с полным приглашением и кнопкой «Вступить в игру».

    Код и так открывает вступление по ссылке, поэтому показывать игру по коду безопасно;
    закрытые/разыгранные/несуществующие игры — пустой ответ.
    """
    code = (inline_query.query or "").strip()
    game = await GameRepo(session).get_game_by_code(code) if code else None
    if not game or game.status != STATUS_OPEN:
        await inline_query.answer([], cache_time=0, is_personal=True)
        return

    link = await create_start_link(inline_query.bot, game.code)
    result = InlineQueryResultArticle(
        id=game.code,
        title=f"🎅 Пригласить в «{game.name}»",
        description=f"Бюджет: {game.money}",
        input_message_content=InputTextMessageContent(
            message_text=invite_card_text(game.name, game.money, game.description),
            parse_mode="HTML",
        ),
        reply_markup=join_keyboard(link),
    )
    await inline_query.answer([result], cache_time=0, is_personal=True)


@game_router.callback_query(F.data.startswith("ojoin_"))
async def owner_join_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    """Создатель вступает в свою игру: спрашиваем имя, дальше — как обычное вступление (finish_join)."""
    game_id = parse_game_id(callback)
    serv = GameService(session)
    dto = await serv.get_game_info_by_id(game_id) if game_id else None
    if not dto:
        await callback.answer("Игра не найдена", show_alert=True)
        return
    if dto.owner_id != callback.from_user.id:
        await callback.answer(OWNER_ERRORS["forbidden"], show_alert=True)
        return
    if (await serv.viewer_roles(dto.id, callback.from_user.id))[1]:
        # Уже участник (старая кнопка) — просто показываем экран игры.
        if await render_game_screen(callback, session, game_id=dto.id):
            await callback.answer()
        return
    if dto.status == STATUS_DRAWN:
        await callback.answer("Подарки уже распределены", show_alert=True)
        return

    await close_side_dialogs(callback, state, session)
    await state.clear()
    await state.set_state(StartRegistration.waiting_name)
    await state.update_data(owner_game_id=dto.id)
    await callback.answer()
    default = (callback.from_user.full_name or "Санта").strip()
    await callback.message.answer(
        f"{join_intro_text(dto.name, dto.description)}\n\n"
        f"Введи как ты будешь подписан:\n"
        f"По умолчанию (отправь «-»): {escape(default)}"
    )


# ---------- создание игры ----------

@game_router.message(Command("create"))
async def enter_name_game(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await finish_wish_session(message, state, session)
    await state.clear()
    await message.answer("🎄 Как назовём игру? Например: «Офис 2026» или «Семья»")
    await state.set_state(NewGame.processing_name)


@game_router.message(PLAIN_TEXT, StateFilter(NewGame.processing_name))
async def enter_money_game(message: Message, state: FSMContext) -> None:
    name = message.text.strip()
    if not name or len(name) > MAX_NAME_LEN:
        await message.answer(f"Имя игры должно быть от 1 до {MAX_NAME_LEN} символов, попробуй ещё раз:")
        return

    await state.update_data(name=name)
    await message.answer("💰 Какой бюджет подарка? Напиши как удобно, например: «300» или «до 50$»")
    await state.set_state(NewGame.processing_money)


@game_router.message(PLAIN_TEXT, StateFilter(NewGame.processing_money))
async def enter_game_money(message: Message, state: FSMContext, session: AsyncSession) -> None:
    money = message.text.strip()
    if not money or len(money) > MAX_NAME_LEN:
        await message.answer(f"Цена должна быть от 1 до {MAX_NAME_LEN} символов, попробуй ещё раз:")
        return

    await state.update_data(money=money)
    await state.set_state(NewGame.processing_description)
    await message.answer(description_prompt_text(None), reply_markup=description_skip_keyboard())


async def _finish_create(
    message: Message, bot, tg_id: int, state: FSMContext, session: AsyncSession, description: str | None
) -> None:
    data = await state.get_data()
    game: Game = await GameService(session).create_game(data["name"], data["money"], tg_id, description)
    await state.clear()

    screen = await game_screen(bot, session, game.id, tg_id)
    screen["text"] = "🎉 Игра создана! Чтобы позвать участников, жми «📨 Приглашение» 👇\n\n" + screen["text"]
    await message.answer(**screen)


@game_router.message(PLAIN_TEXT, StateFilter(NewGame.processing_description))
async def create_new_game(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if len(message.text.strip()) > MAX_DESCRIPTION_LEN:
        await message.answer(f"Описание — до {MAX_DESCRIPTION_LEN} символов. Сократи и пришли снова:")
        return
    await _finish_create(message, message.bot, message.from_user.id, state, session, message.text)


@game_router.callback_query(F.data == "dskip")
async def create_skip_description_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await callback.answer()
    # Старая кнопка «Пропустить» вне создания игры ничего не делает.
    if await state.get_state() != NewGame.processing_description.state:
        return
    await callback.message.edit_reply_markup(reply_markup=None)
    await _finish_create(callback.message, callback.bot, callback.from_user.id, state, session, None)


# ---------- бюджет ----------

MONEY_DRAWN = "Подарки уже распределены — бюджет менять нельзя"


@game_router.callback_query(F.data.startswith("money_"))
async def money_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    dto = await _owned_game_or_alert(callback, session, parse_game_id(callback))
    if not dto:
        return
    if dto.status == STATUS_DRAWN:
        await callback.answer(MONEY_DRAWN, show_alert=True)
        return

    await close_side_dialogs(callback, state, session)
    await state.clear()
    await state.set_state(MoneyInput.waiting)
    await state.update_data(game_id=dto.id)
    await callback.answer()
    await callback.message.answer(
        f"💰 Сейчас: <b>{escape(dto.money)}</b>\n\n"
        f"Пришли новый бюджет подарка одним сообщением (до {MAX_MONEY_LEN} символов).",
        reply_markup=cancel_keyboard(dto.id),
    )


@game_router.message(PLAIN_TEXT, StateFilter(MoneyInput.waiting))
async def money_input(message: Message, state: FSMContext, session: AsyncSession) -> None:
    game_id = (await state.get_data()).get("game_id")
    reason = await GameService(session).set_money(game_id, message.from_user.id, message.text)

    if reason == "too_long":
        await message.answer(f"Бюджет — до {MAX_MONEY_LEN} символов. Сократи и пришли снова:")
        return
    if reason == "empty":
        await message.answer("Пришли бюджет текстом, например: «300» или «до 50$»")
        return
    await state.clear()
    if reason != "ok":
        await message.answer({**OWNER_ERRORS, "drawn": MONEY_DRAWN}.get(reason, "Не получилось сохранить бюджет"))
        return

    screen = await game_screen(message.bot, session, game_id, message.from_user.id)
    if screen:
        await message.answer(**screen)


@game_router.message(~F.text.startswith("/"), StateFilter(MoneyInput.waiting))
async def money_input_not_text(message: Message) -> None:
    await message.answer("Пришли бюджет текстом 🙏")


# ---------- описание игры ----------

async def _owned_game_or_alert(callback: CallbackQuery, session: AsyncSession, game_id: int | None):
    dto = await GameService(session).get_game_info_by_id(game_id) if game_id else None
    if not dto:
        await callback.answer("Игра не найдена", show_alert=True)
        return None
    if dto.owner_id != callback.from_user.id:
        await callback.answer(OWNER_ERRORS["forbidden"], show_alert=True)
        return None
    return dto


@game_router.callback_query(F.data.startswith("desc_"))
async def desc_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    dto = await _owned_game_or_alert(callback, session, parse_game_id(callback))
    if not dto:
        return

    await finish_wish_session(callback, state, session)
    await state.clear()
    await state.set_state(DescInput.waiting)
    await state.update_data(game_id=dto.id)
    await callback.answer()
    await callback.message.answer(
        description_prompt_text(dto.description),
        reply_markup=description_edit_keyboard(dto.id, bool(dto.description)),
    )


@game_router.message(PLAIN_TEXT, StateFilter(DescInput.waiting))
async def desc_input(message: Message, state: FSMContext, session: AsyncSession) -> None:
    game_id = (await state.get_data()).get("game_id")
    reason = await GameService(session).set_description(game_id, message.from_user.id, message.text)

    if reason == "too_long":
        await message.answer(f"Описание — до {MAX_DESCRIPTION_LEN} символов. Сократи и пришли снова:")
        return
    await state.clear()
    if reason != "ok":
        await message.answer(OWNER_ERRORS.get(reason, "Не получилось сохранить описание"))
        return

    screen = await game_screen(message.bot, session, game_id, message.from_user.id)
    if screen:
        await message.answer(**screen)


@game_router.message(~F.text.startswith("/"), StateFilter(DescInput.waiting))
async def desc_input_not_text(message: Message) -> None:
    await message.answer("Пришли описание текстом 🙏")


@game_router.callback_query(F.data.startswith("descdel_"))
async def desc_delete_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    reason = await GameService(session).set_description(game_id, callback.from_user.id, None) if game_id else "not_found"
    if reason != "ok":
        await callback.answer(OWNER_ERRORS.get(reason, "Не получилось"), show_alert=True)
        return

    if await state.get_state() == DescInput.waiting.state:
        await state.clear()
    if await render_game_screen(callback, session, game_id=game_id):
        await callback.answer("Описание удалено")


# ---------- действия на экране игры ----------

async def _change_status(callback: CallbackQuery, session: AsyncSession, *, lock: bool) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    game_serv = GameService(session)
    if lock:
        reason = await game_serv.lock_game(game_id, callback.from_user.id)
    else:
        reason = await game_serv.open_game(game_id, callback.from_user.id)

    if reason != "ok":
        await callback.answer(OWNER_ERRORS.get(reason, "Не получилось"), show_alert=True)
        return

    await render_game_screen(callback, session, game_id=game_id)
    await callback.answer("Группа закрыта 🔒" if lock else "Группа открыта 🔓")


@game_router.callback_query(F.data.startswith("lock_"))
async def check_game_lock(callback: CallbackQuery, session: AsyncSession) -> None:
    await _change_status(callback, session, lock=True)


@game_router.callback_query(F.data.startswith("unlock_"))
async def check_game_unlock(callback: CallbackQuery, session: AsyncSession) -> None:
    await _change_status(callback, session, lock=False)


@game_router.callback_query(F.data.startswith("leave_"))
async def leave_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    """Сначала спрашиваем подтверждение; выход — по «Да, выйти» (leaveok_)."""
    game_id = parse_game_id(callback)
    serv = GameService(session)
    dto = await serv.get_game_info_by_id(game_id) if game_id else None
    if not dto:
        await callback.answer("Игра не найдена", show_alert=True)
        return
    # До подтверждения: не участникам название игры не показываем, а после жеребьёвки выйти нельзя.
    roles = await serv.viewer_roles(dto.id, callback.from_user.id)
    if not roles or not roles[1]:
        await callback.answer("Ты не участник этой игры", show_alert=True)
        return
    if dto.status == STATUS_DRAWN:
        await callback.answer("Подарки уже распределены — выйти нельзя", show_alert=True)
        return

    await callback.answer()
    await callback.message.edit_text(
        f"Точно выйти из «{escape(dto.name)}»? Твои пожелания удалятся.",
        reply_markup=confirm_keyboard(dto.id, "Да, выйти", f"leaveok_{dto.id}"),
    )


@game_router.callback_query(F.data.startswith("leaveok_"))
async def leave_ok_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    player_serv = PlayerService(session)
    reason = await player_serv.leave_game(game_id, callback.from_user.id)

    errors = {
        "not_found": "Игра не найдена",
        "drawn": "Подарки уже распределены — выйти нельзя",
        "not_joined": "Ты не участник этой игры",
    }
    if reason != "ok":
        await callback.answer(errors.get(reason, "Не получилось выйти"), show_alert=True)
        return

    await callback.answer()
    await callback.message.edit_text("Ты вышел из группы ✅", reply_markup=games_back_keyboard())


@game_router.callback_query(F.data.startswith("drop_"))
async def drop_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    """Сначала спрашиваем подтверждение; удаление — по «Да, удалить» (dropok_)."""
    dto = await _owned_game_or_alert(callback, session, parse_game_id(callback))
    if not dto:
        return

    await callback.answer()
    await callback.message.edit_text(
        f"Точно удалить «{escape(dto.name)}»? Все участники, пожелания и жеребьёвка пропадут.",
        reply_markup=confirm_keyboard(dto.id, "Да, удалить", f"dropok_{dto.id}"),
    )


@game_router.callback_query(F.data.startswith("dropok_"))
async def drop_ok_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    serv = GameService(session)
    reason = await serv.drop_game(game_id, callback.from_user.id)

    if reason != "ok":
        await callback.answer(OWNER_ERRORS.get(reason, "Не получилось удалить"), show_alert=True)
        return

    await callback.answer()
    await callback.message.edit_text("Группа удалена 🗑️", reply_markup=games_back_keyboard())


@game_router.callback_query(F.data.startswith("plist_"))
async def plist_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    serv = GameService(session)
    if not await serv.can_view(game_id, callback.from_user.id):
        await callback.answer("Игра не найдена", show_alert=True)
        return

    players = await PlayerService(session).get_list_participants(game_id)
    dto = await serv.get_game_info_by_id(game_id)
    # «🚫 Выгнать» — создателю до жеребьёвки, если есть кого выгонять (кроме себя).
    can_kick = (
        dto.owner_id == callback.from_user.id
        and dto.status != STATUS_DRAWN
        and any(p.tg_id != dto.owner_id for p in players)
    )

    await callback.answer()
    await callback.message.answer(participants_text(players), reply_markup=participants_keyboard(game_id, can_kick))


# ---------- выгнать участников ----------

KICK_PROMPT = "Пришли номера тех, кого выгнать, через запятую, например: 2, 3"
KICK_STALE = "Список устарел — открой «Список участников» заново"


@game_router.callback_query(F.data.startswith("kick_"))
async def kick_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    dto = await _owned_game_or_alert(callback, session, parse_game_id(callback))
    if not dto:
        return
    if dto.status == STATUS_DRAWN:
        await callback.answer("Подарки уже распределены — выгнать нельзя", show_alert=True)
        return

    players = await PlayerService(session).get_list_participants(dto.id)
    await close_side_dialogs(callback, state, session)
    await state.clear()
    await state.set_state(KickInput.waiting)
    # Снимок показанного списка: номера во вводе — по нему, даже если кто-то вступит/выйдет.
    await state.update_data(game_id=dto.id, player_ids=[p.id for p in players])
    await callback.answer()
    # Номера — по этому же списку в этом же сообщении, а не по старому сообщению «Список участников».
    await callback.message.answer(
        f"{participants_text(players)}\n\n{KICK_PROMPT}", reply_markup=kick_prompt_keyboard(dto.id)
    )


@game_router.message(PLAIN_TEXT, StateFilter(KickInput.waiting))
async def kick_input(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    player_ids: list[int] = data.get("player_ids", [])
    numbers = parse_kick_numbers(message.text, len(player_ids))
    if numbers == "format":
        await message.answer("Не понял номера. Пришли числа через запятую, например: 2, 3")
        return
    if numbers == "range":
        await message.answer(f"Таких номеров нет в списке (всего {len(player_ids)}). Пришли снова")
        return

    chosen = [player_ids[n - 1] for n in numbers]
    repo = PlayerRepo(session)
    players = [p for p in [await repo.get_player_by_id(pid) for pid in chosen] if p]
    if any(p.tg_id == message.from_user.id for p in players):
        await message.answer("Себя выгнать нельзя — для этого есть «Покинуть группу»")
        return
    dto = await GameService(session).get_game_info_by_id(data.get("game_id"))
    if not dto or not players:
        await state.clear()
        await message.answer(KICK_STALE)
        return

    await state.update_data(kick_ids=[p.id for p in players])
    names = ", ".join(escape(p.name) for p in players)
    await message.answer(
        f"Выгнать из «{escape(dto.name)}»: {names}? Их пожелания удалятся.",
        reply_markup=confirm_keyboard(dto.id, "Да, выгнать", f"kickok_{dto.id}"),
    )


@game_router.callback_query(F.data.startswith("kickok_"))
async def kick_ok_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    data = await state.get_data()
    if (
        await state.get_state() != KickInput.waiting.state
        or data.get("game_id") != game_id
        or not data.get("kick_ids")
    ):
        await callback.answer(KICK_STALE, show_alert=True)
        return

    serv = PlayerService(session)
    reason, kicked = await serv.kick_players(game_id, callback.from_user.id, data["kick_ids"])
    if reason in ("drawn", "not_found"):
        # Выгонять уже нечего/нельзя — закрываем ввод, иначе следующие цифры дадут новое подтверждение.
        await state.clear()
    if reason != "ok":
        errors = {**OWNER_ERRORS, "drawn": "Подарки уже распределены — выгнать нельзя"}
        await callback.answer(errors.get(reason, "Не получилось"), show_alert=True)
        return
    await state.clear()
    if not kicked:
        # Повторное нажатие «Да»: первое уже выгнало и обновило сообщение — не перетираем его.
        await callback.answer("Уже выгнаны — список обновлён", show_alert=True)
        return

    dto = await GameService(session).get_game_info_by_id(game_id)
    for player in kicked:
        try:
            await callback.bot.send_message(player.tg_id, f"Тебя исключили из игры «{escape(dto.name)}»")
        except Exception:
            pass  # заблокировал бота — исключение всё равно состоялось

    players = await serv.get_list_participants(game_id)
    can_kick = any(p.tg_id != dto.owner_id for p in players)
    names = ", ".join(escape(p.name) for p in kicked)
    await callback.answer()
    try:
        await callback.message.edit_text(
            f"Выгнаны: {names}\n\n{participants_text(players)}",
            reply_markup=participants_keyboard(game_id, can_kick),
        )
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise


@game_router.callback_query(F.data.startswith("draw_"))
async def draw_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    serv = AssignmentService(session)
    res = await serv.draw_and_notify(callback.bot, game_id, callback.from_user.id)

    if not res.ok:
        errors = {
            "not_found": "Игра не найдена",
            "forbidden": "Распределять может только админ игры",
            "already_drawn": "Подарки уже распределены",
            "not_enough": "Нужно минимум 3 участника",
        }
        await callback.answer(errors.get(res.reason, "Не получилось разыграть"), show_alert=True)
        return

    await callback.answer("Распределение сделано 🎲")
    await render_game_screen(callback, session, game_id=game_id)
    await callback.message.answer(f"🎲 Готово! В личку доставлено: ✅ {res.delivered}, ❌ {res.failed}")


@game_router.callback_query(F.data.startswith("my_"))
async def my_cb(callback: CallbackQuery, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    serv = AssignmentService(session)
    res = await serv.get_my_receiver(game_id, callback.from_user.id)

    if not res.ok:
        if res.reason == "not_joined":
            await callback.answer("Ты не участник этой игры", show_alert=True)
        else:
            await callback.answer("Подарки ещё не распределены 🎲", show_alert=True)
        return

    await callback.answer()
    await callback.message.answer(
        receiver_text(res.receiver_name, res.receiver_username, list(res.receiver_wishes)),
        reply_markup=back_keyboard(game_id),
    )


# ---------- пожелания ----------

def wish_screen(wishes: Sequence[Wish], game_id: int) -> dict:
    """Текст и клавиатура экрана пожеланий — для message.answer(**...) / edit_text(**...)."""
    return {
        "text": wish_screen_text([w.text for w in wishes]),
        "reply_markup": wish_screen_keyboard([w.id for w in wishes], game_id),
    }


async def start_wish_session(state: FSMContext, game_id: int) -> None:
    """Открыть экран пожеланий игры. Изменения в других играх этой же сессии не теряем —
    их Сант уведомит «Готово»."""
    changed: list[int] = []
    if await state.get_state() == WishInput.waiting.state:
        changed = (await state.get_data()).get("changed_games", [])
    await state.clear()
    await state.set_state(WishInput.waiting)
    await state.update_data(game_id=game_id, changed_games=changed)


async def mark_wishes_changed(state: FSMContext, game_id: int) -> None:
    changed = (await state.get_data()).get("changed_games", [])
    if game_id not in changed:
        await state.update_data(changed_games=[*changed, game_id])


@game_router.callback_query(F.data.startswith("wish_"))
async def wish_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer()
        return

    res = await PlayerService(session).get_wishes(game_id, callback.from_user.id)
    if not res.ok:
        await callback.answer("Ты не участник этой игры", show_alert=True)
        return

    await start_wish_session(state, game_id)
    await callback.answer()
    await callback.message.answer(**wish_screen(res.wishes, game_id))


def text_with_hidden_links(message: Message) -> str:
    """Текст + URL из гиперссылок «под словом» (text_link): message.text их теряет."""
    text = message.text or ""
    urls = [
        e.url for e in (message.entities or [])
        if e.type == "text_link" and e.url and e.url not in text
    ]
    return "\n".join([text, *dict.fromkeys(urls)])


@game_router.message(PLAIN_TEXT, StateFilter(WishInput.waiting))
async def wish_input(message: Message, state: FSMContext, session: AsyncSession) -> None:
    game_id = (await state.get_data()).get("game_id")
    res = await PlayerService(session).add_wishes(game_id, message.from_user.id, text_with_hidden_links(message))

    if res.reason == "empty":
        return
    if res.reason == "too_long":
        await message.answer(f"Пункт длиннее {MAX_WISH_LEN} символов — сократи и пришли снова")
        return
    if res.reason == "too_many":
        await message.answer(f"Максимум {MAX_WISHES} пунктов — удали лишнее кнопками ❌")
        return
    if res.reason == "too_long_total":
        await message.answer(
            f"Все пожелания вместе — не больше {MAX_WISHES_TOTAL_LEN} символов. "
            "Сократи или удали лишнее кнопками ❌"
        )
        return
    if not res.ok:
        await state.clear()
        await message.answer("Ты больше не участник этой игры")
        return

    await mark_wishes_changed(state, game_id)
    await message.answer(**wish_screen(res.wishes, game_id))


@game_router.callback_query(F.data.startswith("wdel_"))
async def wish_delete_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    wish_id = parse_game_id(callback)
    res = await PlayerService(session).remove_wish(callback.from_user.id, wish_id) if wish_id else None
    if not res or not res.ok:
        await callback.answer("Пункт уже удалён", show_alert=True)
        return

    # Кнопка могла быть нажата на старом сообщении. Сессию пожеланий открываем/продолжаем,
    # только если пользователь не в другом диалоге (ввод имени, создание игры и т.п.).
    current = await state.get_state()
    if current is None or current == WishInput.waiting.state:
        if current is None:
            await state.set_state(WishInput.waiting)
        await state.update_data(game_id=res.game_id)
        await mark_wishes_changed(state, res.game_id)
    await callback.answer()
    await callback.message.edit_text(**wish_screen(res.wishes, res.game_id))


async def finish_wish_session(
    event: Message | CallbackQuery, state: FSMContext, session: AsyncSession
) -> int | None:
    """Уведомить Сант изменённых игр и закрыть сессию; вернуть игру сессии.
    Вызывается из «Готово»/«К игре» и при любом уходе с экрана пожеланий (кнопки игр, команды).
    Если открыт другой диалог (вступление, создание игры) — ничего не трогает."""
    if await state.get_state() != WishInput.waiting.state:
        return None
    data = await state.get_data()
    serv = PlayerService(session)
    for game_id in data.get("changed_games", []):
        await serv.notify_santa(event.bot, game_id, event.from_user.id)
    await state.clear()
    return data.get("game_id")


@game_router.callback_query(F.data == "wdone")
async def wish_done_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    game_id = await finish_wish_session(callback, state, session)
    await callback.answer("Сохранено ✅")
    await callback.message.edit_reply_markup(reply_markup=open_game_keyboard(game_id) if game_id else None)


@game_router.callback_query(F.data.startswith("wback_"))
async def wish_back_cb(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    # Сначала закрываем сессию, как «Готово», — даже если экран игры уже не откроется
    # (вышел из игры, её удалили): иначе Санта не узнает об изменениях, а следующее
    # сообщение пользователя молча станет пожеланием.
    await finish_wish_session(callback, state, session)

    game_id = parse_game_id(callback)
    if game_id is None:
        await callback.answer("Игра не найдена", show_alert=True)
        return
    if await render_game_screen(callback, session, game_id=game_id):
        await callback.answer("Сохранено ✅")


# Фото, стикеры и т.п. Команды пропускаем — их должны обработать их хендлеры
# (/join и /start живут в start_router, который подключён после этого).
@game_router.message(~F.text.startswith("/"), StateFilter(WishInput.waiting))
async def wish_input_not_text(message: Message) -> None:
    await message.answer("Пришли пожелания текстом 🙏")
