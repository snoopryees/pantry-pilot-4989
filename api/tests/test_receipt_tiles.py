"""Reading a tall receipt in tiles: the model's answers parsed, joined and tidied (no model)."""

import importlib.util

import pytest
from PIL import Image

from app.services import receipt_reader


@pytest.fixture(scope="module")
def reader():
    """ml/receipt_reader/try_cord_v2.py, loaded the way the API loads it (no torch needed)."""
    spec = importlib.util.spec_from_file_location("tiles_under_test", receipt_reader.ML_READER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def line(name: str, price: str) -> dict:
    return {"nm": name, "price": price}


PMOZZ = line("GV PMOZZ 627735276330", "4.98")
CHEESE = line("GV 3CHS BLD 627735276440", "4.98")
TOMATO = line("TOMATO HH 000000047990", "2.15")
PERSIMMON = line("PERSIMMON VA 204427000000", "4.88")
CANTALOUPE = line("CANTALOUPE 000000040500", "3.97")
MUSHROOM = line("MUSHROOM 628915641490", "1.24")
BEANS = line("BNS MARLE 057000086110", "1.44")


def names(lines: list[dict]) -> list[str]:
    return [entry["nm"].split()[0] for entry in lines]


def test_lines_without_a_menu_wrapper_are_kept(reader):
    # On some tiles the model answers with the lines themselves; those used to be dropped.
    assert reader._menu_lines([PMOZZ, CHEESE]) == [PMOZZ, CHEESE]
    assert reader._menu_lines(PMOZZ) == [PMOZZ]
    assert reader._menu_lines({"menu": [PMOZZ]}) == [PMOZZ]
    assert reader._menu_lines({"menu": PMOZZ}) == [PMOZZ]
    assert reader._menu_lines({"total": {"total_price": "9.96"}}) == []


def test_the_overlap_is_kept_once(reader):
    joined = reader._join([PMOZZ, CHEESE, TOMATO], [CHEESE, TOMATO, PERSIMMON])
    assert names(joined) == ["GV", "GV", "TOMATO", "PERSIMMON"]


def test_a_line_read_twice_in_one_tile_is_kept_once(reader):
    # Tile 2 read PERSIMMON twice; tile 3 shows it once. That stutter used to make the join fail,
    # and every line tile 3 shared with tile 2 was added again.
    misread = line("PERSTMMON VA 2044270000000", "4.88")
    stuttered = [PMOZZ, CHEESE, TOMATO, misread, misread]
    joined = reader._join(stuttered, [PMOZZ, CHEESE, TOMATO, PERSIMMON, CANTALOUPE])
    assert names(joined) == ["GV", "GV", "TOMATO", "PERSTMMON", "CANTALOUPE"]


def test_real_repeats_stay(reader):
    joined = reader._join([CANTALOUPE, MUSHROOM, MUSHROOM], [MUSHROOM, MUSHROOM, BEANS])
    assert names(joined) == ["CANTALOUPE", "MUSHROOM", "MUSHROOM", "BNS"]
    # The new tile starts at the second MUSHROOM: still only two.
    joined = reader._join([CANTALOUPE, MUSHROOM, MUSHROOM], [MUSHROOM, BEANS])
    assert names(joined) == ["CANTALOUPE", "MUSHROOM", "MUSHROOM", "BNS"]


def test_a_line_one_tile_missed_is_kept(reader):
    # The new tile missed CHEESE; the earlier one read it.
    joined = reader._join([PMOZZ, CHEESE, TOMATO], [PMOZZ, TOMATO, PERSIMMON])
    assert names(joined) == ["GV", "GV", "TOMATO", "PERSIMMON"]
    # The earlier tile missed CHEESE; the new one read it.
    joined = reader._join([PMOZZ, TOMATO], [PMOZZ, CHEESE, TOMATO, PERSIMMON])
    assert names(joined) == ["GV", "GV", "TOMATO", "PERSIMMON"]


def test_tiles_that_share_no_line_are_added_whole(reader):
    assert reader._join([PMOZZ], [CANTALOUPE]) == [PMOZZ, CANTALOUPE]
    assert reader._join([], [CANTALOUPE]) == [CANTALOUPE]
    assert reader._join([PMOZZ], []) == [PMOZZ]


def test_the_date_comes_from_the_footer(reader):
    footer = [line("TC C507CA15B56CB67", "027"), line("*Pin Verified 11/11/26 09 08:20", "0001")]
    assert reader.find_date([PMOZZ, *footer]) == "2026-11-11"
    assert reader.find_date([PMOZZ]) is None
    assert reader.find_date([line("RECEIPT 13/45/26", "1.00")]) is None  # not a real date


def test_a_weight_read_by_the_model_survives_tidying(reader):
    pork = {"nm": "GROUND PK 221247000000", "cnt": "0.896 kg", "unitprice": "8.11", "price": "7.27"}
    (kept,) = reader.tidy_lines([pork])
    assert (kept["cnt"], kept["unitprice"]) == ("0.896 kg", "8.11")
    read = receipt_reader.split_line(kept["nm"], kept["price"], kept["cnt"], kept["unitprice"])
    assert read == ("GROUND PK", "221247000000", "7.27", "0.896 kg", "8.11")


def test_payment_lines_are_tidied_away(reader):
    junk = [line("*Pin Verified 06:17", "6.17"), line("THANK YOU", "1.00")]
    assert reader.tidy_lines([PMOZZ, *junk]) == [PMOZZ]


def test_neighbours_at_the_same_price_are_different_lines(reader):
    assert not reader._same_line(PMOZZ, CHEESE)  # most of the code matches, the name doesn't
    assert reader._same_line(PERSIMMON, line("PERSTMMON VA 2044270000000", "4.88"))  # misread
    assert reader._same_line(line("OREO THIN 066721028990", "2.98"), line("OREQ THIN", "2.98"))


def test_read_auto_joins_every_tile(reader, monkeypatch):
    """A tall photo read as 3 tiles: a {"menu"} answer, a bare list with a stutter, and a tile
    that overlaps it (so the stutter shows) and ends in the footer."""
    answers = iter(
        [
            {"menu": [PMOZZ, CHEESE, TOMATO]},
            [TOMATO, PERSIMMON, PERSIMMON, CANTALOUPE],
            {"menu": [TOMATO, PERSIMMON, CANTALOUPE, line("*Pin Verified 11/11/26 09:08", "0001")]},
        ]
    )
    monkeypatch.setattr(reader, "read_receipt", lambda *args, **kwargs: next(answers))
    tall = Image.new("RGB", (300, 300 * 4 // 3 * 2))  # two tiles high: 3 tiles at half overlap
    assert len(reader.tile_boxes(*tall.size, overlap=reader.AUTO_OVERLAP)) == 3

    parsed = reader.read_auto(tall, None, None, "cpu")
    assert names(parsed["menu"]) == ["GV", "GV", "TOMATO", "PERSIMMON", "CANTALOUPE"]
    assert parsed["date"] == "2026-11-11"
