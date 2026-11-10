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


def test_plan_runs_through_graph():
    for name in ("Spinach, bagged", "Chicken thighs"):
        client.post("/pantry", json={"name": name, "storage": "fridge"})

    res = client.get("/plan")

    assert res.status_code == 200
    body = res.json()
    assert body["meals"]
    assert body["critic"].startswith("Checked")


def test_plan_is_not_marked_checked_when_food_is_missing():
    res = client.get("/plan")

    assert res.status_code == 200
    assert res.json()["critic"].startswith("Could not confirm")
    assert "spinach" in res.json()["critic"]


def test_receipt_rejects_non_images():
    res = client.post("/receipts", files={"image": ("r.txt", b"hello", "text/plain")})
    assert res.status_code == 415


def test_receipt_stub():
    res = client.post("/receipts", files={"image": ("r.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert res.status_code == 200
    assert res.json()["store"] == "Walmart"


def test_package_date_overrides_estimate():
    pkg = date(2026, 10, 23)
    assert estimate_best_before(date(2026, 10, 21), "fridge", package_date=pkg) == pkg


def test_strip_sensitive_removes_card_details():
    cleaned = strip_sensitive("MILK 2% 4L 5.97\nVISA ****1234 APPROVED\nTC# 1234 5678")
    assert "1234" not in cleaned
    assert "MILK 2% 4L 5.97" in cleaned
