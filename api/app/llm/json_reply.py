"""Read a JSON object out of an LLM reply, even when the model got the JSON slightly wrong.

The providers' JSON modes (see router.py) make broken replies rare, not impossible: a reply can
still have a missing comma, a stray quote inside a string, text around the object, or be cut off
by the output limit. Those are repaired here instead of throwing the whole reply away and asking
the model again, which costs another long LLM call.
"""

import json

from json_repair import repair_json


def parse_json_object(text: str) -> dict:
    """The JSON object in `text`. Raises ValueError when there is none to find.

    A strict parse is tried first. If it fails, the object is repaired (missing commas, single
    quotes, trailing commas, an unfinished ending) and parsed again. Anything before the first
    `{` or after the last `}` (``` fences, chatter) is ignored.
    """
    start = text.find("{")
    if start == -1:
        raise ValueError("reply contained no JSON object")
    end = text.rfind("}")
    # A reply cut off by the token limit has no closing brace: take everything after the first.
    candidate = text[start : end + 1] if end > start else text[start:]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        parsed = json.loads(repair_json(candidate))
    if not isinstance(parsed, dict):
        raise ValueError("reply contained no JSON object")
    return parsed
