"""Reading JSON out of LLM replies: the strict case, the repairs, and what still fails."""

import pytest

from app.llm.json_reply import parse_json_object


def test_plain_json_is_read_as_is():
    assert parse_json_object('{"meals": [{"title": "Soup"}]}') == {"meals": [{"title": "Soup"}]}


def test_fences_and_chatter_around_the_object_are_ignored():
    reply = 'Here you go:\n```json\n{"a": 1}\n```\nHope that helps!'

    assert parse_json_object(reply) == {"a": 1}


def test_a_missing_comma_is_repaired():
    # The failure from the logs: "Expecting ',' delimiter".
    reply = '{"meals": [{"title": "Soup", "day": 0} {"title": "Stew", "day": 1}]}'

    assert [m["title"] for m in parse_json_object(reply)["meals"]] == ["Soup", "Stew"]


def test_a_trailing_comma_is_repaired():
    assert parse_json_object('{"a": [1, 2,], "b": 3,}') == {"a": [1, 2], "b": 3}


def test_a_reply_cut_off_by_the_token_limit_keeps_what_was_finished():
    reply = '{"meals": [{"title": "Soup", "day": 0}, {"title": "Stew", "da'

    meals = parse_json_object(reply)["meals"]

    assert meals[0] == {"title": "Soup", "day": 0}


@pytest.mark.parametrize("reply", ["", "I can't help with that.", "[1, 2, 3]"])
def test_a_reply_with_no_object_is_an_error(reply):
    with pytest.raises(ValueError):
        parse_json_object(reply)
