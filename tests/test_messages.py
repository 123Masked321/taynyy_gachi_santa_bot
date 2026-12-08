from types import SimpleNamespace

from src.app.bot.keyboards import (
    back_keyboard,
    game_keyboard,
    games_back_keyboard,
    games_list_keyboard,
    open_game_keyboard,
    wish_screen_keyboard,
)
from src.app.bot.messages import (
    draw_notification_text,
    games_list_text,
    receiver_text,
    wish_block,
    wish_screen_text,
    wish_updated_text,
)


def buttons(markup) -> list[tuple[str, str]]:
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row]


def test_wish_block_numbered_and_escaped():
    text = wish_block(["<b>носки</b> & шарф", "https://ozon.ru/t/1"])
    assert text == "🎁 Пожелания:\n1. &lt;b&gt;носки&lt;/b&gt; &amp; шарф\n2. https://ozon.ru/t/1"


def test_wish_block_empty():
    assert wish_block([]) == "🎁 Пожеланий нет"


def test_receiver_and_draw_texts_list():
    rec = receiver_text("<Ваня>", "vanya", ["лего", "носки"])
    assert "Твой получатель: <b>&lt;Ваня&gt;</b> (@vanya)" in rec
    assert "1. лего\n2. носки" in rec
    assert receiver_text("Ваня", None, []).endswith("🎁 Пожеланий нет")

    dm = draw_notification_text("<Игра>", "Ваня", "vanya", "<1000", ["лего"])
    assert "«&lt;Игра&gt;»" in dm and "&lt;1000" in dm and "1. лего" in dm


def test_wish_updated_text():
    text = wish_updated_text("Игра", ["<новое>"])
    assert text.startswith("✏️ Твой получатель в игре «Игра» обновил пожелания:\n")
    assert "1. &lt;новое&gt;" in text


def test_wish_screen_text_empty_and_filled():
    empty = wish_screen_text([])
    assert empty.startswith("🎁 Пока пусто")
    assert "каждая строка — отдельный пункт" in empty

    filled = wish_screen_text(["<a>", "b"])
    assert filled.startswith("🎁 Твои пожелания:\n1. &lt;a&gt;\n2. b")
    assert "«✅ Готово»" in filled


def test_wish_screen_keyboard():
    done_back = [("✅ Готово", "wdone"), ("⬅️ К игре", "wback_5")]
    assert buttons(wish_screen_keyboard([7, 9], 5)) == [("❌ 1", "wdel_7"), ("❌ 2", "wdel_9"), *done_back]
    assert buttons(wish_screen_keyboard([], 5)) == done_back

    rows = wish_screen_keyboard(list(range(1, 8)), 5).inline_keyboard
    assert [len(r) for r in rows] == [5, 2, 2]


def kb_callbacks(**kwargs) -> list[str]:
    return [cb for _, cb in buttons(game_keyboard(1, **kwargs))]


def test_game_keyboard_owner_only():
    assert kb_callbacks(is_owner=True, is_participant=False, status="open") == [
        "plist_1", "invite_1", "ojoin_1", "lock_1", "draw_1", "money_1", "desc_1", "drop_1", "games",
    ]
    assert kb_callbacks(is_owner=True, is_participant=False, status="locked") == [
        "plist_1", "ojoin_1", "unlock_1", "draw_1", "money_1", "desc_1", "drop_1", "games",
    ]
    assert kb_callbacks(is_owner=True, is_participant=False, status="drawn") == ["plist_1", "desc_1", "drop_1", "games"]


def test_game_keyboard_participant_only():
    assert kb_callbacks(is_owner=False, is_participant=True, status="open") == [
        "plist_1", "invite_1", "my_1", "wish_1", "leave_1", "games",
    ]
    assert kb_callbacks(is_owner=False, is_participant=True, status="drawn") == [
        "plist_1", "my_1", "wish_1", "games",
    ]


def test_game_keyboard_owner_participant():
    assert kb_callbacks(is_owner=True, is_participant=True, status="open") == [
        "plist_1", "invite_1", "my_1", "wish_1", "leave_1", "lock_1", "draw_1", "money_1", "desc_1", "drop_1", "games",
    ]
    assert buttons(game_keyboard(1, is_owner=True, is_participant=True, status="open"))[-1] == (
        "⬅️ К списку игр", "games",
    )


def test_games_list_keyboard_marks_owned():
    games = [SimpleNamespace(id=5, name="Офис", owner_id=100), SimpleNamespace(id=3, name="Друзья", owner_id=7)]
    assert buttons(games_list_keyboard(games, 100)) == [("👑 Офис", "game_5"), ("🎁 Друзья", "game_3")]


def test_small_keyboards():
    assert buttons(back_keyboard(3)) == [("⬅️ К игре", "back_3")]
    assert buttons(games_back_keyboard()) == [("⬅️ К списку игр", "games")]
    assert buttons(open_game_keyboard(3)) == [("🎁 Открыть игру", "game_3")]


def test_games_list_text():
    assert games_list_text(True) == "🎁 Твои игры:"
    assert games_list_text(False) == "У тебя пока нет игр — создай: /create или вступи по ссылке-приглашению"


def visible(html_text: str) -> str:
    """Текст так, как его считает Telegram: без тегов, с раскрытыми сущностями."""
    import html
    import re

    return html.unescape(re.sub(r"<[^>]+>", "", html_text))


def test_long_lists_fit_telegram_limit():
    # Обходит лимит ввода (например, два сообщения обработались одновременно) — показ всё равно не должен падать.
    wishes = ["x" * 1000] * 20
    long_name, long_money = "Н" * 100, "₽" * 100

    texts = [
        wish_block(wishes),
        wish_screen_text(wishes),
        receiver_text("И" * 64, "u" * 32, wishes),
        draw_notification_text(long_name, "И" * 64, "u" * 32, long_money, wishes),
        wish_updated_text(long_name, wishes),
    ]
    for t in texts:
        assert len(visible(t)) <= 4096
        assert "не поместилось" in t


def test_list_within_budget_is_not_truncated():
    wishes = ["y" * 1000] * 3
    assert "не поместилось" not in wish_block(wishes)
    assert wish_block(wishes).count("y" * 1000) == 3


def test_description_block_escaped():
    from src.app.bot.messages import description_block

    assert description_block(None) == ""
    assert description_block("<b>28.12</b> & https://x.y/1") == "\n📝 &lt;b&gt;28.12&lt;/b&gt; &amp; https://x.y/1"


def test_game_info_with_and_without_description():
    from src.app.bot.messages import game_info_text
    from src.app.services.game_service import GameInfoDTO

    base = dict(id=1, name="Игра", code="C", status="open", participants=3, money="1000", owner_id=1)
    without = game_info_text(GameInfoDTO(**base))
    assert "📝" not in without
    # Без описания: название, пустая строка, дальше остальное (без лишних пустых строк).
    assert without.startswith("<b>🎄 Игра</b>\n\n🔑 Код:")

    with_desc = game_info_text(GameInfoDTO(**base, description="обмен <28.12>"))
    # Описание сразу под названием, остальное — через пустую строку.
    assert with_desc.startswith("<b>🎄 Игра</b>\n📝 обмен &lt;28.12&gt;\n\n🔑 Код:")
    assert with_desc.endswith("💰 Бюджет подарка: <b>1000</b>")


def test_draw_dm_contains_description():
    dm = draw_notification_text("Игра", "Ваня", None, "1000", ["лего"], "обмен <28.12>")
    assert "Бюджет подарка: 1000\n📝 обмен &lt;28.12&gt;" in dm
    assert "📝" not in draw_notification_text("Игра", "Ваня", None, "1000", [])


def test_join_intro_text():
    from src.app.bot.messages import join_intro_text

    assert join_intro_text("<Офис>", "обмен 28.12") == "Вступаешь в <b>«&lt;Офис&gt;»</b>\n📝 обмен 28.12"
    assert join_intro_text("Офис", None) == "Вступаешь в <b>«Офис»</b>"


def test_description_prompt_text():
    from src.app.bot.messages import description_prompt_text

    assert "дата и место обмена" in description_prompt_text(None)
    current = description_prompt_text("старое <описание>")
    assert "старое &lt;описание&gt;" in current


def test_description_keyboards():
    from src.app.bot.keyboards import description_edit_keyboard, description_skip_keyboard

    assert buttons(description_skip_keyboard()) == [("Пропустить", "dskip")]
    assert buttons(description_edit_keyboard(4, True)) == [("🗑 Удалить описание", "descdel_4"), ("Отмена", "game_4")]
    assert buttons(description_edit_keyboard(4, False)) == [("Отмена", "game_4")]


def test_confirm_keyboard():
    from src.app.bot.keyboards import confirm_keyboard

    assert buttons(confirm_keyboard(4, "Да, удалить", "dropok_4")) == [("Да, удалить", "dropok_4"), ("Отмена", "game_4")]


def test_draw_dm_with_long_description_fits_telegram_limit():
    dm = draw_notification_text("Н" * 100, "И" * 64, "u" * 32, "₽" * 100, ["x" * 1000] * 20, "о" * 1000)
    assert len(visible(dm)) <= 4096
    assert "о" * 1000 in dm and "не поместилось" in dm


def test_owner_keyboard_join_button():
    join = ("➕ Участвовать", "ojoin_1")
    for status in ("open", "locked"):
        assert join in buttons(game_keyboard(1, is_owner=True, is_participant=False, status=status))
    assert join not in buttons(game_keyboard(1, is_owner=True, is_participant=False, status="drawn"))
    assert join not in buttons(game_keyboard(1, is_owner=True, is_participant=True, status="open"))
    assert join not in buttons(game_keyboard(1, is_owner=False, is_participant=True, status="open"))


def test_participants_keyboard():
    from src.app.bot.keyboards import kick_prompt_keyboard, participants_keyboard

    assert buttons(participants_keyboard(4, can_kick=True)) == [("🚫 Выгнать", "kick_4"), ("⬅️ К игре", "back_4")]
    assert buttons(participants_keyboard(4, can_kick=False)) == [("⬅️ К игре", "back_4")]
    assert buttons(kick_prompt_keyboard(4)) == [("Отмена", "game_4")]


def test_owner_budget_button():
    budget = ("💰 Бюджет", "money_1")
    for status in ("open", "locked"):
        assert budget in buttons(game_keyboard(1, is_owner=True, is_participant=False, status=status))
    assert budget not in buttons(game_keyboard(1, is_owner=True, is_participant=False, status="drawn"))
    assert budget not in buttons(game_keyboard(1, is_owner=False, is_participant=True, status="open"))


def test_invite_button_only_while_open():
    invite = ("📨 Приглашение", "invite_1")
    for owner, participant in ((True, False), (False, True), (True, True)):
        assert invite in buttons(game_keyboard(1, is_owner=owner, is_participant=participant, status="open"))
        for status in ("locked", "drawn"):
            assert invite not in buttons(game_keyboard(1, is_owner=owner, is_participant=participant, status=status))


def test_invite_text():
    from src.app.bot.messages import invite_text

    text = invite_text("<Офис>", "до 50$", "обмен <28.12>", "https://t.me/b?start=C")
    assert text.startswith("🎅 Зову тебя в Тайного Санту!\n\n")
    assert "🎄 <b>&lt;Офис&gt;</b>\n💰 Бюджет: до 50$\n📝 обмен &lt;28.12&gt;" in text
    assert text.endswith("Жми, чтобы вступить 👇\nhttps://t.me/b?start=C")
    assert "📝" not in invite_text("Офис", "300", None, "https://t.me/b?start=C")


def test_invite_share_url_and_keyboard():
    from urllib.parse import parse_qs, urlparse

    from src.app.bot.keyboards import invite_keyboard
    from src.app.bot.messages import INVITE_SHARE_TEXT_LIMIT, invite_share_url

    link = "https://t.me/b?start=C"
    url = invite_share_url("<Офис>", "300", "о" * 1000, link)
    assert url.startswith("https://t.me/share/url?")
    query = parse_qs(urlparse(url).query)
    assert query["url"] == [link]
    text = query["text"][0]
    assert "🎄 <Офис>" in text and "💰 Бюджет: 300" in text and "&lt;" not in text
    assert len(text) <= INVITE_SHARE_TEXT_LIMIT and "…" in text

    short = parse_qs(urlparse(invite_share_url("Офис", "300", "обмен 28.12", link)).query)["text"][0]
    assert "📝 обмен 28.12" in short and "…" not in short

    kb = invite_keyboard(url)
    assert [(b.text, b.url) for row in kb.inline_keyboard for b in row] == [("📤 Отправить друзьям", url)]


def test_invite_share_url_worst_case_length():
    from src.app.bot.messages import invite_share_url

    url = invite_share_url("Н" * 100, "₽" * 100, "о" * 1000, "https://t.me/taynyy_gachi_santa_bot?start=M4CE34SJ")
    assert len(url) <= 2048


def test_invite_share_url_emoji_worst_cases():
    from urllib.parse import parse_qs, urlparse

    from src.app.bot.messages import invite_share_url

    link = "https://t.me/taynyy_gachi_santa_bot?start=M4CE34SJ"
    for name, money, desc in (
        ("Н" * 100, "₽" * 100, "🎁" * 1000),
        ("🎄" * 100, "💰" * 100, "🎁" * 1000),
        ("🎄" * 100, "💰" * 100, None),
    ):
        url = invite_share_url(name, money, desc, link)
        assert len(url) <= 2048, (name[:1], desc and desc[:1], len(url))
        assert parse_qs(urlparse(url).query)["url"] == [link]


def test_invite_share_url_spaces_and_arrow():
    from urllib.parse import parse_qs, urlparse

    from src.app.bot.messages import invite_share_url

    url = invite_share_url("Офис 2026", "до 50$", "обмен 28.12", "https://t.me/b?start=C")
    assert "+" not in url
    text = parse_qs(urlparse(url).query)["text"][0]
    assert "🎄 Офис 2026" in text
    # Telegram ставит ссылку над текстом — стрелка должна смотреть вверх.
    assert "👆" in text and "👇" not in text


def test_game_screen_status_and_invite_link_by_state():
    from src.app.bot.messages import game_info_text
    from src.app.services.game_service import GameInfoDTO

    base = dict(id=1, name="Игра", code="C", participants=3, money="1000", owner_id=1)

    # Ссылки на экране нет ни в каком состоянии — приглашают кнопкой «📨 Приглашение».
    opened = game_info_text(GameInfoDTO(**base, status="open"))
    assert "📌 ⏳ Жеребьёвка впереди (набор открыт)" in opened
    assert opened.endswith("💰 Бюджет подарка: <b>1000</b>")

    locked = game_info_text(GameInfoDTO(**base, status="locked"))
    assert "📌 ⏳ Жеребьёвка впереди (набор закрыт)" in locked
    assert locked.endswith("💰 Бюджет подарка: <b>1000</b>")

    drawn = game_info_text(GameInfoDTO(**base, status="drawn"))
    assert "📌 🎲 Жеребьёвка проведена — подарки в пути!\n" in drawn
    assert "(подарки распределены)" not in drawn
    assert drawn.endswith("💰 Бюджет подарка: <b>1000</b>")

    for text in (opened, locked, drawn):
        assert "Приглашение" not in text and "https://" not in text
