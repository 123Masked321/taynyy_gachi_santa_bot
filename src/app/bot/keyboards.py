from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.app.db.models import Game
from src.app.services.game_service import STATUS_DRAWN, STATUS_OPEN

BACK_TEXT = "⬅️ К игре"
GAMES_TEXT = "⬅️ К списку игр"


def game_keyboard(game_id: int, *, is_owner: bool, is_participant: bool, status: str) -> InlineKeyboardMarkup:
    """Кнопки экрана игры по ролям зрителя: создатель-участник видит обе группы."""
    kb = InlineKeyboardBuilder()
    drawn = status == STATUS_DRAWN

    kb.button(text="Список участников", callback_data=f"plist_{game_id}")
    if status == STATUS_OPEN:
        # Звать людей имеет смысл, только пока набор открыт.
        kb.button(text="📨 Приглашение", callback_data=f"invite_{game_id}")

    if is_owner and not is_participant and not drawn:
        kb.button(text="➕ Участвовать", callback_data=f"ojoin_{game_id}")

    if is_participant:
        kb.button(text="Мой получатель", callback_data=f"my_{game_id}")
        kb.button(text="✏️ Мои пожелания", callback_data=f"wish_{game_id}")
        if not drawn:
            kb.button(text="Покинуть группу", callback_data=f"leave_{game_id}")

    if is_owner:
        if not drawn:
            if status == STATUS_OPEN:
                kb.button(text="🔒 Закрыть группу", callback_data=f"lock_{game_id}")
            else:
                kb.button(text="🔓 Открыть группу", callback_data=f"unlock_{game_id}")
            kb.button(text="🎲 Распределить подарки", callback_data=f"draw_{game_id}")
            # Бюджет — только до жеребьёвки: после неё Санты уже получили его в письме.
            kb.button(text="💰 Бюджет", callback_data=f"money_{game_id}")
        kb.button(text="📝 Описание", callback_data=f"desc_{game_id}")
        kb.button(text="Удалить группу", callback_data=f"drop_{game_id}")

    kb.button(text=GAMES_TEXT, callback_data="games")
    kb.adjust(1)
    return kb.as_markup()


def invite_keyboard(game_code: str) -> InlineKeyboardMarkup:
    """«Отправить друзьям» через inline-режим: Telegram откроет выбор чата и подставит
    «@бот КОД», бот предложит карточку с полным приглашением (invite_inline_query)."""
    kb = InlineKeyboardBuilder()
    kb.button(text="📤 Отправить друзьям", switch_inline_query=game_code)
    return kb.as_markup()


def join_keyboard(link: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🎅 Вступить в игру", url=link)
    return kb.as_markup()


def participants_keyboard(game_id: int, can_kick: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if can_kick:
        kb.button(text="🚫 Выгнать", callback_data=f"kick_{game_id}")
    kb.button(text=BACK_TEXT, callback_data=f"back_{game_id}")
    kb.adjust(2)
    return kb.as_markup()


def cancel_keyboard(game_id: int) -> InlineKeyboardMarkup:
    """«Отмена» — вернуться на экран игры (game_cb закрывает открытый ввод)."""
    kb = InlineKeyboardBuilder()
    kb.button(text="Отмена", callback_data=f"game_{game_id}")
    return kb.as_markup()


def kick_prompt_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return cancel_keyboard(game_id)


def description_skip_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Пропустить", callback_data="dskip")
    return kb.as_markup()


def description_edit_keyboard(game_id: int, has_description: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if has_description:
        kb.button(text="🗑 Удалить описание", callback_data=f"descdel_{game_id}")
    kb.button(text="Отмена", callback_data=f"game_{game_id}")
    kb.adjust(1)
    return kb.as_markup()


def confirm_keyboard(game_id: int, yes_text: str, yes_cb: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=yes_text, callback_data=yes_cb)
    kb.button(text="Отмена", callback_data=f"game_{game_id}")
    kb.adjust(2)
    return kb.as_markup()


def games_list_keyboard(games: list[Game], tg_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for game in games:
        mark = "👑" if game.owner_id == tg_id else "🎁"
        kb.button(text=f"{mark} {game.name}", callback_data=f"game_{game.id}")
    kb.adjust(1)
    return kb.as_markup()


def back_keyboard(game_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=BACK_TEXT, callback_data=f"back_{game_id}")
    return kb.as_markup()


def games_back_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=GAMES_TEXT, callback_data="games")
    return kb.as_markup()


def open_game_keyboard(game_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🎁 Открыть игру", callback_data=f"game_{game_id}")
    return kb.as_markup()


def wish_screen_keyboard(wish_ids: list[int], game_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for n, wish_id in enumerate(wish_ids, start=1):
        kb.button(text=f"❌ {n}", callback_data=f"wdel_{wish_id}")
    kb.adjust(5)
    kb.row(
        InlineKeyboardButton(text="✅ Готово", callback_data="wdone"),
        InlineKeyboardButton(text=BACK_TEXT, callback_data=f"wback_{game_id}"),
    )
    return kb.as_markup()
