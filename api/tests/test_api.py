from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.services.foodkeeper import estimate_best_before
from app.services.privacy import strip_sensitive

client = TestClient(app)


def test_health():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_receipt_rejects_non_images():
    res = client.post("/receipts", files={"image": ("r.txt", b"hello", "text/plain")})
    assert res.status_code == 415


def test_receipt_stub():
    res = client.post("/receipts", files={"image": ("r.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert res.status_code == 200
    receipt = res.json()
    assert receipt["sample"] is True  # no reader in tests, so it's the sample: can't be saved
    assert receipt["store"] == "Walmart"
    assert receipt["purchasedOn"] == date.today().isoformat()
    lines = receipt["needsReview"] + receipt["matched"]
    assert receipt["itemsRead"] == len(lines)
    # Every line has what the pantry needs, so the review screen can save it as is.
    for line in lines:
        assert line["name"] and line["storage"] in ("fridge", "freezer", "pantry")
    assert {line["review"] for line in receipt["needsReview"]} == {"name", "date"}
    assert all(line["review"] is None for line in receipt["matched"])
    unknown = next(line for line in lines if line["review"] == "name")
    assert unknown["bestBefore"] is None  # estimated once the user names it


def test_package_date_overrides_estimate():
    pkg = date(2026, 10, 23)
    assert estimate_best_before(date(2026, 10, 21), "fridge", package_date=pkg) == pkg


def test_strip_sensitive_removes_card_details():
    cleaned = strip_sensitive("MILK 2% 4L 5.97\nVISA ****1234 APPROVED\nTC# 1234 5678")
    assert "1234" not in cleaned
    assert "MILK 2% 4L 5.97" in cleaned
