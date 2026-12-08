from aiogram.fsm.state import State, StatesGroup


class WishInput(StatesGroup):
    """Ждём текст пожеланий; в данных состояния лежит game_id."""

    waiting = State()


class DescInput(StatesGroup):
    """Ждём текст описания игры от её создателя; в данных — game_id."""

    waiting = State()


class StartRegistration(StatesGroup):
    """Ждём имя при вступлении: в данных join_code (по ссылке) или owner_game_id (создатель кнопкой)."""

    waiting_name = State()


class KickInput(StatesGroup):
    """Создатель вводит номера участников, которых выгнать; в данных — game_id, player_ids, kick_ids."""

    waiting = State()


class MoneyInput(StatesGroup):
    """Создатель вводит новый бюджет игры; в данных — game_id."""

    waiting = State()
