"""TheMealDB's free-text measures ("200g", "1 1/2 cups", "2 chopped", "to serve") as amounts.

Amounts use the pantry's units (models.Unit): grams, millilitres or a count. Weights and volumes
are converted (1 kg = 1000 g, 1 tbsp = 15 ml, 1 cup = 240 ml); a number with no unit, or with a
word like "large" or "cloves", is a count. A measure with no number ("pinch", "to taste") has no
amount, and the app asks instead of guessing.
"""

import re

# Units, as written in TheMealDB, to (pantry unit, how many of it).
_UNITS: dict[str, tuple[str, float]] = {
    "g": ("g", 1),
    "gram": ("g", 1),
    "grams": ("g", 1),
    "gr": ("g", 1),
    "kg": ("g", 1000),
    "kilo": ("g", 1000),
    "kilos": ("g", 1000),
    "kilogram": ("g", 1000),
    "kilograms": ("g", 1000),
    "oz": ("g", 28.35),
    "ounce": ("g", 28.35),
    "ounces": ("g", 28.35),
    "lb": ("g", 453.6),
    "lbs": ("g", 453.6),
    "pound": ("g", 453.6),
    "pounds": ("g", 453.6),
    "ml": ("ml", 1),
    "millilitre": ("ml", 1),
    "millilitres": ("ml", 1),
    "milliliter": ("ml", 1),
    "milliliters": ("ml", 1),
    "cl": ("ml", 10),
    "dl": ("ml", 100),
    "l": ("ml", 1000),
    "litre": ("ml", 1000),
    "litres": ("ml", 1000),
    "liter": ("ml", 1000),
    "liters": ("ml", 1000),
    "tsp": ("ml", 5),
    "teaspoon": ("ml", 5),
    "teaspoons": ("ml", 5),
    "tbsp": ("ml", 15),
    "tbs": ("ml", 15),
    "tblsp": ("ml", 15),
    "tablespoon": ("ml", 15),
    "tablespoons": ("ml", 15),
    "cup": ("ml", 240),
    "cups": ("ml", 240),
    "pint": ("ml", 568),
    "pints": ("ml", 568),
}

_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 0.125}

# A number: "2", "1.5", "1/2", "1 1/2". Then an optional unit word right after it.
_NUMBER = r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?)"
_AMOUNT = re.compile(_NUMBER + r"\s*([a-z]+)?")


def _number(text: str) -> float:
    text = text.replace(",", ".").strip()
    if " " in text:  # "1 1/2"
        whole, fraction = text.split(None, 1)
        return float(whole) + _number(fraction)
    if "/" in text:
        top, bottom = text.split("/", 1)
        return float(top) / float(bottom) if float(bottom) else 0.0
    return float(text)


def parse_measure(measure: str) -> tuple[float | None, str | None]:
    """The amount in a measure, as (quantity, unit) with unit "g", "ml" or "count", or
    (None, None) when it has no number.

    "1 x 400g tin" is 400 g: a weight or volume anywhere in the text beats a count.
    """
    text = (measure or "").lower()
    for symbol, value in _FRACTIONS.items():
        text = re.sub(rf"(\d)\s*{symbol}", lambda m, v=value: f"{int(m.group(1)) + v}", text)
        text = text.replace(symbol, str(value))
    matches = list(_AMOUNT.finditer(text))
    if not matches:
        return None, None
    for match in matches:  # a weight or volume first
        unit = match.group(2)
        if unit in _UNITS:
            pantry_unit, factor = _UNITS[unit]
            return round(_number(match.group(1)) * factor, 2), pantry_unit
    return _number(matches[0].group(1)), "count"
