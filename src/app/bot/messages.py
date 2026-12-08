from __future__ import annotations

from html import escape

from src.app.db.models import Player
from src.app.services.game_service import GameInfoDTO, STATUS_DRAWN, STATUS_LOCKED, STATUS_OPEN

STATUS_TITLES = {
    STATUS_OPEN: "набор открыт",
    STATUS_LOCKED: "набор закрыт",
    STATUS_DRAWN: "подарки распределены",
}


def welcome_text() -> str:
    return (
        "<b>🎅 Тайный Гачи Санта</b>\n\n"
        "Хо-хо-хо! Я помогу устроить обмен подарками: собери друзей, коллег или семью, "
        "а кто кому дарит — решу я сам, и никто не узнает раньше времени 🤫\n\n"
        "✨ /create — создать игру\n"
        "🔗 Вступить — по ссылке-приглашению или /join КОД\n"
        "🎁 /groups — твои игры\n"
    )


def games_list_text(has_games: bool) -> str:
    if has_games:
        return "🎁 Твои игры:"
    return "У тебя пока нет игр — создай: /create или вступи по ссылке-приглашению"


def game_info_text(dto: GameInfoDTO) -> str:
    if dto.status == STATUS_DRAWN:
        status_line = "🎲 Жеребьёвка проведена — подарки в пути!"
    else:
        # До жеребьёвки в скобках — открыт ли набор (после неё это уже не важно).
        status_line = f"⏳ Жеребьёвка впереди ({escape(STATUS_TITLES.get(dto.status, dto.status))})"
    # Описание — сразу под названием, всё остальное — ниже через пустую строку.
    # Ссылки на экране нет: приглашают кнопкой «📨 Приглашение» (готовое сообщение со ссылкой).
    return (
        f"<b>🎄 {escape(dto.name)}</b>{description_block(dto.description)}\n\n"
        f"🔑 Код: <code>{escape(dto.code)}</code>\n"
        f"📌 {status_line}\n"
        f"👥 Участников: <b>{dto.participants}</b>\n"
        f"💰 Бюджет подарка: <b>{escape(dto.money)}</b>"
    )


def participants_text(players: list[Player]) -> str:
    if not players:
        return "Участников пока нет."

    lines = ["<b>👥 Участники:</b>"]
    for i, p in enumerate(players, start=1):
        uname = f"@{escape(p.username)}" if p.username else ""
        lines.append(f"{i}. {escape(p.name)} {uname}".strip())
    return "\n".join(lines)


# Сколько видимых символов списка пожеланий помещаем в одно сообщение. Лимит Telegram — 4096,
# остаток — на шапку (игра, имя, бюджет). Ввод ограничен 3000 символами, но список всё равно
# может оказаться длиннее (два сообщения обработались одновременно) — тогда обрезаем, а не падаем.
WISH_RENDER_BUDGET = 3300


def _numbered(wishes: list[str], budget: int = WISH_RENDER_BUDGET) -> str:
    lines: list[str] = []
    used = 0
    for i, wish in enumerate(wishes, start=1):
        line = f"{i}. {wish}"
        if used + len(line) + 1 > budget:
            lines.append(f"… и ещё {len(wishes) - i + 1} — не поместилось")
            break
        lines.append(f"{i}. {escape(wish)}")
        used += len(line) + 1
    return "\n".join(lines)


def wish_block(wishes: list[str], budget: int = WISH_RENDER_BUDGET) -> str:
    if not wishes:
        return "🎁 Пожеланий нет"
    return f"🎁 Пожелания:\n{_numbered(wishes, budget)}"


def description_block(description: str | None) -> str:
    """Строка описания с переносом в начале ("" — описания нет); ставится сразу после предыдущей строки."""
    return f"\n📝 {escape(description)}" if description else ""


def join_intro_text(game_name: str, description: str | None) -> str:
    return f"Вступаешь в <b>«{escape(game_name)}»</b>{description_block(description)}"


def description_prompt_text(current: str | None) -> str:
    head = f"Сейчас:{description_block(current)}\n\n" if current else ""
    return (
        f"{head}Опиши игру одним сообщением: дата и место обмена, правила, тема "
        "(до 1000 символов)."
    )


def _receiver_line(name: str, username: str | None) -> str:
    uname = f" (@{escape(username)})" if username else ""
    return f"🎯 Твой получатель: <b>{escape(name)}</b>{uname}"


def receiver_text(name: str, username: str | None, wishes: list[str]) -> str:
    return f"{_receiver_line(name, username)}\n{wish_block(wishes)}"


def draw_notification_text(
    game_name: str,
    receiver_name: str,
    receiver_username: str | None,
    money: str,
    wishes: list[str],
    description: str | None = None,
) -> str:
    # Описание отъедает место у списка пожеланий, чтобы сообщение влезло в 4096 символов.
    budget = WISH_RENDER_BUDGET - (len(description) if description else 0)
    return (
        f"🎅 Жеребьёвка в игре «{escape(game_name)}» прошла!\n\n"
        f"{_receiver_line(receiver_name, receiver_username)}\n"
        f"💰 Бюджет подарка: {escape(money)}{description_block(description)}\n"
        f"{wish_block(wishes, budget)}\n\n"
        "Тсс… это секрет, никому не говори 🤫"
    )


def wish_updated_text(game_name: str, wishes: list[str]) -> str:
    return f"✏️ Твой получатель в игре «{escape(game_name)}» обновил пожелания:\n{wish_block(wishes)}"


def wish_screen_text(wishes: list[str]) -> str:
    head = f"🎁 Твои пожелания:\n{_numbered(wishes)}" if wishes else "🎁 Пока пусто"
    return (
        f"{head}\n\n"
        "Пришли сообщение — добавлю (каждая строка — отдельный пункт). "
        "Убрать — кнопки ❌, закончить — «✅ Готово»."
    )


# ---------- приглашение ----------

INVITE_HEAD = "🎅 Зову тебя в Тайного Санту!"
INVITE_TAIL = "Жми, чтобы вступить 👇"


def invite_card_text(game_name: str, money: str, description: str | None) -> str:
    """Текст приглашения без ссылки: название, бюджет и описание целиком."""
    desc = f"\n📝 {escape(description)}" if description else ""
    return f"{INVITE_HEAD}\n\n🎄 <b>{escape(game_name)}</b>\n💰 Бюджет: {escape(money)}{desc}"


def invite_text(game_name: str, money: str, description: str | None, link: str) -> str:
    """Готовое сообщение-приглашение в чате с ботом: переслать или скопировать целиком."""
    return f"{invite_card_text(game_name, money, description)}\n\n{INVITE_TAIL}\n{link}"
