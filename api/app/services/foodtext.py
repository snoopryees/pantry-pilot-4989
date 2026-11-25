"""Small helpers for comparing food names."""

import re
import unicodedata
from dataclasses import dataclass

_WORD = re.compile(r"[a-z]+")


def singular(word: str) -> str:
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith(("oes", "ches", "shes", "xes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def words(text: str) -> list[str]:
    """Lowercase singular words, with accents removed: "Consommé Tomatoes" -> consomme, tomato."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return [singular(word) for word in _WORD.findall(plain)]


# Words at the end of a name that describe the food or its package rather than say what it is:
# "Cheddar cheese, sliced", "Milk 2%, 4 L", "Peanut butter smooth".
_DESCRIBING = frozenset(
    words(
        "bag bagged baby boneless box bunch can canned chopped crunchy cube diced dozen extra "
        "family fresh frozen jar large lean light medium organic original pack plain ripe salted "
        "sliced skinless small smooth tray unsalted value whole"
    )
    + words("g kg mg l ml lb oz ct pk x")
)
# A part or cut of a food: "Chicken thighs" is chicken, "Celery stalks" is celery.
_PARTS = frozenset(
    words(
        "breast chop clove cutlet drumstick fillet filet heart leg loin rib shank shoulder stalk "
        "steak stick tenderloin thigh wing"
    )
)
_JOINING = frozenset({"with", "in"})
# The main word is right but the word before it makes it a different food: peanut butter isn't
# butter, coconut milk isn't milk. Only the obvious ones; anything else falls to the main word.
_DIFFERENT_FOOD = {
    ("peanut", "butter"),
    ("almond", "butter"),
    ("apple", "butter"),
    ("cocoa", "butter"),
    ("coconut", "milk"),
    ("coconut", "cream"),
    ("cream", "cheese"),
}


@dataclass(frozen=True)
class FoodName:
    """A food's name as the matcher sees it: all its words, and the word that says what it is."""

    words: frozenset[str]
    main: str | None
    modifier: str | None  # the word just before `main`, for _DIFFERENT_FOOD


def food_name(text: str) -> FoodName:
    """What a name says the food is. English puts the food last, so it's the last word before a
    comma, skipping words that describe it and stepping back over a part or cut: potato chips are
    chips, Merci milk chocolate is chocolate, chicken thighs are chicken, "Spinach, bagged" is
    spinach."""
    every = words(text)
    named = [w for w in words(text.split(",")[0]) if w not in _DESCRIBING] or every
    # "Beans with pork in tomato sauce" and "Tuna in water" are beans and tuna: the food comes
    # before "with" or "in".
    cut = next((i for i, w in enumerate(named) if w in _JOINING and i > 0), len(named))
    named = named[:cut]
    while len(named) > 1 and named[-1] in _PARTS:
        named = named[:-1]
    main = named[-1] if named else None
    modifier = named[-2] if len(named) > 1 else None
    return FoodName(frozenset(every), main, modifier)


def covers(item: FoodName, ingredient: FoodName) -> bool:
    """Whether a pantry item (or a grocery) is the food an ingredient asks for: the ingredient's
    words are all in the item's name and the item's main word is one of them. Russet potatoes
    cover potatoes; potato chips, milk chocolate and peanut butter don't cover potatoes, milk
    or butter."""
    if not ingredient.words or not ingredient.words <= item.words:
        return False
    if item.main not in ingredient.words:
        return False
    different = (item.modifier, item.main) in _DIFFERENT_FOOD
    return not different or item.modifier in ingredient.words


def same_food(a: FoodName, b: FoodName) -> bool:
    """Either name covers the other: "Chicken" and "Chicken thighs", either way round."""
    return covers(a, b) or covers(b, a)
