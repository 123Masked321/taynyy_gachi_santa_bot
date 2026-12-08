import re


def parse_kick_numbers(text: str, count: int) -> list[int] | str:
    """Номера участников из ввода «2, 3» (запятые и/или пробелы).

    Возвращает отсортированные уникальные номера 1..count, либо код ошибки:
    'format' — пусто или есть что-то кроме чисел; 'range' — номера нет в списке.
    """
    tokens = [t for t in re.split(r"[,\s]+", text or "") if t]
    # Только ASCII-цифры: str.isdigit() пропускает «²» и арабские цифры, на которых int() падает или путает.
    if not tokens or not all(re.fullmatch(r"[0-9]+", t) for t in tokens):
        return "format"
    numbers = sorted({int(t) for t in tokens})
    if numbers[0] < 1 or numbers[-1] > count:
        return "range"
    return numbers
