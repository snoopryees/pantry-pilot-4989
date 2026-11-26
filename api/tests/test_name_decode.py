"""Receipt name decoding: one LLM call per receipt, private details stripped, failures fall back."""

import asyncio

import pytest
from langchain_core.messages import AIMessage

from app.services import name_decode
from app.services.name_decode import DecodedName, decode_names


class FakeLLM:
    """Records each prompt and answers with the given replies in order."""

    def __init__(self, *replies: str | Exception):
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def ainvoke(self, prompt: str) -> AIMessage:
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return AIMessage(content=reply)


@pytest.fixture(autouse=True)
def fresh_cache():
    name_decode.clear_cache()
    yield
    name_decode.clear_cache()


def use(monkeypatch, *replies: str | Exception) -> FakeLLM:
    fake = FakeLLM(*replies)
    monkeypatch.setattr(name_decode, "get_llm", lambda **_: fake)
    return fake


def decode(names: list[str]) -> list[DecodedName | None]:
    return asyncio.run(decode_names(names))


def test_decodes_names_in_order(monkeypatch):
    use(
        monkeypatch,
        '```json\n{"items":[{"n":2,"name":"pork belly","storage":"fridge","food":true},'
        '{"n":1,"name":"vienna sausages","storage":"pantry","food":true},'
        '{"n":3,"name":"reusable bag","storage":"pantry","food":false}]}\n```',
    )
    assert decode(["VIENNA SAUS", "PK BELLIES", "REUSABLE BAG"]) == [
        DecodedName(name="vienna sausages", storage="pantry", food=True),
        DecodedName(name="pork belly", storage="fridge", food=True),
        DecodedName(name="reusable bag", storage="pantry", food=False),
    ]


def test_only_stripped_names_reach_the_llm(monkeypatch):
    fake = use(monkeypatch, '{"items":[{"n":1,"name":"pork belly","storage":"fridge"}]}')
    decode(["PK BELLIES TC# 4789-6463"])
    assert "PK BELLIES" in fake.prompts[0]
    assert "4789" not in fake.prompts[0]


def test_an_unknown_or_bad_item_is_none_and_the_rest_still_decode(monkeypatch):
    use(
        monkeypatch,
        '{"items":[{"n":1,"name":null},{"n":2,"name":"persimmon","storage":"cupboard"},'
        '{"n":3,"name":"white beans","storage":"pantry"}]}',
    )
    assert decode(["MB FLVR SML", "PERSIMMON VA", "WHT BEANS"]) == [
        None,
        None,
        DecodedName(name="white beans", storage="pantry", food=True),
    ]


def test_not_food_needs_a_name(monkeypatch):
    # gpt-oss gives "food": false to food it can't place; dropping those would lose real food.
    use(
        monkeypatch,
        '{"items":[{"n":1,"name":null,"storage":null,"food":false},'
        '{"n":2,"name":"toothpaste","storage":null,"food":false}]}',
    )
    sauce, toothpaste = decode(["NDO MED 490", "COLG REG TP"])
    assert sauce is None  # the user names it on Review
    assert toothpaste == DecodedName(name="toothpaste", storage="pantry", food=False)


def test_the_prompt_says_pet_food_isnt_food(monkeypatch):
    fake = use(monkeypatch, '{"items":[]}')
    decode(["MB FLVR SML"])
    assert "pet food" in fake.prompts[0]


@pytest.mark.parametrize("reply", ["Sorry, I can't help with that.", RuntimeError("no provider")])
def test_a_failure_falls_back_to_none(monkeypatch, reply):
    use(monkeypatch, reply)
    assert decode(["VIENNA SAUS", "PK BELLIES"]) == [None, None]


def test_repeated_names_are_asked_once(monkeypatch):
    fake = use(monkeypatch, '{"items":[{"n":1,"name":"mushrooms","storage":"fridge"}]}')
    first = decode(["MUSHROOM", "MUSHROOM"])
    again = decode(["MUSHROOM"])
    assert first == [DecodedName(name="mushrooms", storage="fridge", food=True)] * 2
    assert again == first[:1]
    assert len(fake.prompts) == 1
    assert fake.prompts[0].count("MUSHROOM") == 1


def test_no_names_means_no_llm_call():
    assert decode([]) == []  # the autouse no_real_llm fixture would raise if it were called


def test_reads_the_usual_amount_for_each_name(monkeypatch):
    use(
        monkeypatch,
        '{"items":['
        '{"n":1,"name":"whole wheat bread","storage":"pantry","q":675,"u":"g"},'
        '{"n":2,"name":"milk","storage":"fridge","q":"4000","u":"ML"},'
        '{"n":3,"name":"eggs","storage":"fridge","q":12,"u":"count"},'
        '{"n":4,"name":"chips","storage":"pantry","q":"a bag","u":"g"},'
        '{"n":5,"name":"rice","storage":"pantry","q":900000,"u":"g"},'
        '{"n":6,"name":"cheese","storage":"fridge","q":400,"u":"lb"},'
        '{"n":7,"name":"salt","storage":"pantry"}]}',
    )
    amounts = [d.amount for d in decode(["BRD", "MILK 4L", "EGGS", "CHIPS", "RICE", "CHS", "SALT"])]
    assert amounts == [
        (675, "g"),
        (4000, "ml"),
        (12, "count"),
        None,  # not a number: the name is still kept
        None,  # 900 kg is a misread, not a package
        None,  # not a unit the pantry tracks
        None,  # not given
    ]
