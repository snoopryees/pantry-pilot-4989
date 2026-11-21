"""Score a receipt reader's output against ground truth. No torch, so the API's venv can use it too.

An item counts as read when a predicted line has the same price and a name at least NAME_MATCH
similar (difflib ratio, ignoring case, punctuation and where the printed code sits). Each
predicted line can match one item.
"""

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

NAME_MATCH = 0.6
_PRICE = re.compile(r"-?\d+[.,]\d{2}")
_LONG_DIGITS = re.compile(r"\d{5,}")
# A printed item code: the last run of 4+ digits in a line, as Walmart prints "TOMATO 057836021900".
_CODE = re.compile(r"(\d{4,})(?!.*\d{4,})")


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _text(value) -> str:
    return " ".join(_text(v) for v in value) if isinstance(value, list) else str(value or "")


def _price(value) -> float | None:
    found = _PRICE.findall(_text(value))
    return float(found[-1].replace(",", ".")) if found else None


def _normal(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _normal(a), _normal(b)).ratio()


def _blocks(parsed) -> list[dict]:
    """Donut returns one object, or a list of them when it starts the structure over."""
    return [block for block in _as_list(parsed) if isinstance(block, dict)]


def printed_code(line: dict) -> str:
    """The item code on a predicted line: its own code field, else the last digit run in the name."""
    if line.get("code"):
        return re.sub(r"\D", "", line["code"])
    match = _CODE.search(line.get("name", ""))
    return match[1] if match else ""


def predicted_lines(parsed) -> list[dict]:
    """The model's item lines as {"name", "code", "price"}: our "items" schema or CORD's "menu"."""
    lines = []
    for block in _blocks(parsed):
        for line in _as_list(block.get("items")):
            if isinstance(line, dict) and line.get("type", "item") == "item":
                lines.append(
                    {
                        "name": _text(line.get("name")),
                        "code": _text(line.get("code")),
                        "price": _price(line.get("price")),
                    }
                )
        for line in _as_list(block.get("menu")):
            if isinstance(line, dict):
                lines.append(
                    {
                        "name": _text(line.get("nm")),
                        "code": "",
                        "price": _price(line.get("price")),
                        "kg": kilograms(_text(line.get("cnt"))),
                    }
                )
    return lines


_KG = re.compile(r"(\d+[.,]\d+)\s*kg", re.I)


def kilograms(text: str) -> float | None:
    """0.896 from "0.896 kg" or "0.896 kg @ $8.11 /kg"; None when there's no weight."""
    found = _KG.search(text or "")
    return float(found[1].replace(",", ".")) if found else None


def load_truth(folder: Path) -> dict[str, dict]:
    """{"photo": {"store", "lines": [...], "total"?}} from metadata.jsonl or ground_truth.json."""
    metadata = folder / "metadata.jsonl"
    if metadata.exists():
        truth = {}
        for row in metadata.read_text(encoding="utf-8").splitlines():
            if not row.strip():
                continue
            row = json.loads(row)
            parse = json.loads(row["ground_truth"])["gt_parse"]
            truth[row["file_name"]] = {
                "store": parse.get("store", ""),
                "purchased_on": parse.get("purchase_date", ""),
                "items_sold": parse.get("items_sold"),
                "lines": [
                    {
                        "kind": item.get("type", "item"),
                        "code": item.get("code", ""),
                        "name": item.get("name", ""),
                        "price": float(item["price"]),
                        "food": item.get("food", True),
                        "weight": item.get("weight", ""),
                    }
                    for item in parse.get("items", [])
                ],
            }
        return truth
    path = folder / "ground_truth.json"
    if not path.exists():
        return {}
    return {k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items() if k[0] != "_"}


def match_items(parsed, truth: dict) -> tuple[list[tuple[dict, dict | None]], int]:
    """([(true item, matching predicted line or None)], number of predicted lines)."""
    items = [line for line in truth["lines"] if line.get("kind") == "item"]
    predicted = predicted_lines(parsed)
    unused = list(range(len(predicted)))
    pairs = []
    for item in items:
        best, best_score = None, 0.0
        for i in unused:
            line = predicted[i]
            if line["price"] is None or abs(line["price"] - item["price"]) > 0.005:
                continue
            code = item.get("code", "")
            similarity = max(
                _similarity(item["name"], line["name"]),
                # The name with long digit runs (printed codes) taken out, wherever they were.
                _similarity(item["name"], _LONG_DIGITS.sub(" ", line["name"])),
                _similarity(f"{code} {item['name']}", line["name"]),
                _similarity(f"{item['name']} {code}", line["name"]),
            )
            if similarity > best_score:
                best, best_score = i, similarity
        if best is not None and best_score >= NAME_MATCH:
            unused.remove(best)
            pairs.append((item, predicted[best]))
        else:
            pairs.append((item, None))
    return pairs, len(predicted)


def score(parsed, truth: dict) -> dict:
    pairs, predicted = match_items(parsed, truth)
    matched = [(item, line) for item, line in pairs if line is not None]
    codes = 0
    for item, line in matched:
        code = item.get("code", "").split(" ")[0]
        if code and code in re.sub(r"\D", "", f"{line['code']} {line['name']}"):
            codes += 1

    # "total" is one object, or a list of them when Donut sees more than one total block.
    totals = [
        _price(block.get("total_price"))
        for top in _blocks(parsed)
        for block in _as_list(top.get("total"))
        if isinstance(block, dict)
    ]
    total = next((t for t in totals if t is not None), None)
    # Weighed items: the weight read exactly (to the gram), of those whose line was read.
    weighed = [(item, line) for item, line in matched if kilograms(item.get("weight", ""))]
    weights = sum(
        line.get("kg") is not None and abs(line["kg"] - kilograms(item["weight"])) < 0.0005
        for item, line in weighed
    )
    printed_on = truth.get("purchased_on") or ""
    found_on = parsed.get("date") if isinstance(parsed, dict) else None
    return {
        "items": len(pairs),
        "predicted": predicted,
        "matched": len(matched),
        "codes": codes,
        "weighed": len(weighed),
        "weights": weights,
        # None when the ground truth has no date (only read_auto's output carries one).
        "date_ok": None if not printed_on else found_on == printed_on,
        # The "# ITEMS SOLD N" count; None when the receipt doesn't print one.
        "count_ok": None
        if truth.get("items_sold") is None
        else isinstance(parsed, dict) and parsed.get("items_sold") == truth["items_sold"],
        # None when the ground truth has no total to compare with.
        "total_ok": None
        if "total" not in truth
        else total is not None and abs(total - truth["total"]) <= 0.005,
    }


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"
