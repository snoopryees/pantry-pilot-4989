"""Turn receipt names Open Food Facts doesn't know ("VIENNA SAUS") into pantry items with an LLM.

Receipts print short, upper-case names. When a code finds no product (weighed in-store items,
products missing from Open Food Facts), the name is all there is. One LLM call decodes a whole
receipt's names: a plain item name, where it's kept, whether it's food at all, and how much of
it a shopper usually buys (the pantry's "how much is left" when the receipt and Open Food Facts
don't say).

Only the names go to the LLM, never codes or prices, and each goes through strip_sensitive first.
A name the LLM can't decode, or any failure, comes back as None: the Review receipt screen then
shows the receipt's own name for the user to fix, so a failure never blocks a scan.
"""

import logging

from pydantic import BaseModel, ValidationError, field_validator

from app.llm.json_reply import parse_json_object
from app.llm.router import get_llm
from app.models import Storage, Unit
from app.services.privacy import strip_sensitive

log = logging.getLogger(__name__)

PROMPT = """These are item names from a Canadian Walmart receipt, shortened by the till.
For each one, give the plain grocery item a shopper would recognise, in English, without the
brand or size (e.g. "GV WHEAT BRD" -> "whole wheat bread", "VIENNA SAUS" -> "vienna sausages",
"PK BELLIES" -> "pork belly"). Keep the till's word order where it decides the food: "MILK CHOC"
is milk chocolate, a candy kept in the pantry, not chocolate milk, a drink; "Chocolat (Storck)" is
a Merci chocolate bar. Some lines also give the product's name and brand after a dash
("BECEL STICKS — Batonnets (Becel)" -> "margarine"); use both, as the product name may be French
or vague. Keep "canned" in the name of anything sold in a can ("PF CORN BF" -> "canned corned
beef"). Say where it's kept at home before opening: "fridge", "freezer" or "pantry". Cans and
jars sold off the shelf stay in the pantry until opened, even ones refrigerated after opening
("CON QUESO — Salsa con queso (Tostitos)" -> "salsa con queso", "pantry"). Set "food" to
false for anything that isn't food or drink for people: pet food and treats aren't food
("MB FLVR SML" is Milk-Bone dog biscuits, so "name": "dog biscuits", "food": false). Anything
not food still gets a plain name ("shopping bag", "toothpaste"). If you can't tell what a name
is, set "name" to null and "food" to true rather than guessing.

Also give how much of it one line usually is in a Canadian grocery store, as "q" (a number) and
"u": "g" for solid food, "ml" for drinks and liquids, "count" for things counted one by one.
Use the size in the name when there is one ("MILK 2% 4L" -> 4000 ml). Otherwise use the usual
package: "GV WHEAT BRD" -> 675 g, "LG EGGS 12" -> 12 count, "LAYS BBQ" -> 235 g. Produce sold
by the piece is one piece ("CANTALOUPE" -> 1 count); produce sold by weight whose weight isn't
on the line is the usual amount bought ("BANANAS" -> 1000 g). Set "q" and "u" to null when you
can't tell.

{names}

Reply with only compact JSON:
{{"items":[{{"n":1,"name":"...","storage":"pantry","food":true,"q":675,"u":"g"}}]}}"""


# The most a guessed amount can be: past these it's a misread, not a package (a 50 kg sack of
# rice is the biggest thing a grocery store sells by the line).
_MOST: dict[str, float] = {"g": 50_000, "ml": 50_000, "count": 200}


class DecodedName(BaseModel):
    name: str
    storage: Storage
    food: bool
    # How much one line usually is, guessed from the name: (675, "g"). None when not known.
    amount: tuple[float, Unit] | None = None


class _Reply(BaseModel):
    n: int
    name: str | None = None
    storage: Storage = "pantry"
    food: bool = True
    q: float | None = None
    u: str | None = None

    @property
    def amount(self) -> tuple[float, Unit] | None:
        """The guessed amount, or None when it's missing, in another unit or not believable."""
        unit = (self.u or "").strip().lower()
        if self.q is None or unit not in _MOST or not 0 < self.q <= _MOST[unit]:
            return None
        return (round(self.q), unit) if self.q >= 1 else None

    @field_validator("q", mode="before")
    @classmethod
    def _unreadable_amount(cls, value):
        # A bad amount ("about 2", a list) loses the amount, never the name with it.
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    @field_validator("u", mode="before")
    @classmethod
    def _unit_text(cls, value):
        return value if isinstance(value, str) else None

    @field_validator("storage", mode="before")
    @classmethod
    def _null_storage(cls, value):
        # gpt-oss on Groq answers "storage": null for names it can't place (2026-11-21); that
        # item used to fail validation and be thrown away.
        return "pantry" if value is None else value


_cache: dict[str, DecodedName | None] = {}


def clear_cache() -> None:
    _cache.clear()


def _parse(text: str) -> list[_Reply]:
    items = parse_json_object(text).get("items", [])
    replies = []
    for item in items:
        try:
            replies.append(_Reply.model_validate(item))
        except ValidationError:  # one bad item doesn't spoil the rest
            continue
    return replies


async def decode_names(names: list[str]) -> list[DecodedName | None]:
    """Decode receipt names, in order. None where a name couldn't be decoded."""
    cleaned = [" ".join(strip_sensitive(name).replace("[removed]", " ").split()) for name in names]
    todo = list(dict.fromkeys(name for name in cleaned if name and name not in _cache))
    if todo:
        numbered = "\n".join(f"{i}. {name}" for i, name in enumerate(todo, 1))
        try:
            reply = await get_llm(fast=True).ainvoke(PROMPT.format(names=numbered))
            # .text skips any reasoning blocks (see app/llm/router.py).
            decoded = {r.n: r for r in _parse(reply.text)}
        except Exception as err:  # no LLM reachable, or an unreadable reply: fall back, don't fail
            log.warning("name decoding failed for %d names: %s", len(todo), err)
            return [_cache.get(name) for name in cleaned]
        for i, name in enumerate(todo, 1):
            r = decoded.get(i)
            found = r and r.name and r.name.strip()
            if found:
                _cache[name] = DecodedName(
                    name=r.name.strip(), storage=r.storage, food=r.food, amount=r.amount
                )
            else:
                # Not named: the user names it on Review. "Not food" without a name doesn't
                # count, because gpt-oss answers "food": false for food it can't place (NDO MED
                # 490, Nando's sauce), and the line would vanish from the receipt unseen.
                _cache[name] = None
    return [_cache.get(name) for name in cleaned]
