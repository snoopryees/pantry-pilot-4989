"""Small helpers for comparing food names."""

import re
import unicodedata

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
