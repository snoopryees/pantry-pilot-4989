"""The crop the user sets on the phone: checked, then used to cut out and square up the receipt."""

import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import app
from app.services.receipt_reader import parse_corners, straighten

client = TestClient(app)
JPEG = ("r.jpg", b"\xff\xd8\xff", "image/jpeg")
WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]]


def test_parse_corners_reads_four_points():
    assert parse_corners(json.dumps([[0.1, 0.2], [0.9, 0.2], [0.9, 0.8], [0.1, 0.8]])) == [
        (0.1, 0.2),
        (0.9, 0.2),
        (0.9, 0.8),
        (0.1, 0.8),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "couldn't be read"),
        (json.dumps([[0, 0], [1, 0], [1, 1]]), "four corners"),
        (json.dumps([[0, 0], [1.2, 0], [1, 1], [0, 1]]), "four corners"),
        (json.dumps([[0.5, 0.5], [0.51, 0.5], [0.51, 0.51], [0.5, 0.51]]), "too small"),
    ],
)
def test_parse_corners_rejects_unusable_crops(text, message):
    with pytest.raises(ValueError, match=message):
        parse_corners(text)


def test_straighten_cuts_out_and_squares_up_a_tilted_receipt():
    # A white "receipt" leaning on a dark desk, with a black mark near its top-left corner.
    photo = Image.new("RGB", (400, 600), (40, 40, 40))
    draw = ImageDraw.Draw(photo)
    receipt = [(120, 60), (300, 80), (280, 560), (100, 540)]  # tl, tr, br, bl
    draw.polygon(receipt, fill=(250, 250, 250))
    draw.rectangle((130, 85, 140, 95), fill=(0, 0, 0))
    corners = [(x / photo.width, y / photo.height) for x, y in receipt]

    out = straighten(photo, corners)

    assert 175 <= out.width <= 185 and 475 <= out.height <= 485  # the receipt's own edge lengths
    middle = out.getpixel((out.width // 2, out.height // 2))
    assert min(middle) > 200  # all paper, no desk
    corner_mark = out.crop((0, 0, 40, 40)).convert("L").getextrema()[0]
    assert corner_mark < 50  # the mark stayed near the top-left: not flipped or rotated


def test_corners_at_the_photo_edges_leave_it_as_it_is():
    photo = Image.new("RGB", (300, 500), (255, 255, 255))
    assert straighten(photo, [tuple(p) for p in WHOLE]) is photo


def test_upload_rejects_a_bad_crop_with_a_plain_message():
    res = client.post(
        "/receipts", files={"image": JPEG}, data={"corners": json.dumps([[0, 0], [1, 0]])}
    )
    assert res.status_code == 422
    assert "four corners" in res.json()["detail"]


def test_upload_with_a_crop_still_gives_the_sample_without_the_reader():
    res = client.post("/receipts", files={"image": JPEG}, data={"corners": json.dumps(WHOLE)})
    assert res.status_code == 200
    assert res.json()["sample"] is True
