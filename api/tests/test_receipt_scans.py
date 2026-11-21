"""Receipts read in the background: start, poll, latest, resolve, and the "ready" push."""

import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import PushSubscriptionRow, ReceiptScanRow
from app.main import app
from app.models import ReceiptLine, ReceiptResult
from app.routers import receipts
from app.services import receipt_reader
from tests.conftest import TEST_USER, sign_in_as

client = TestClient(app)
JPEG = ("r.jpg", b"\xff\xd8\xff", "image/jpeg")
WHOLE = json.dumps([[0, 0], [1, 0], [1, 1], [0, 1]])

READ = ReceiptResult(
    store="Walmart",
    purchased_on=date(2026, 11, 19),
    items_read=2,
    needs_review=[ReceiptLine(id="r1", name="Bananas", storage="pantry", review="date")],
    matched=[ReceiptLine(id="r2", name="Milk", storage="fridge")],
)


@pytest.fixture
def reader(monkeypatch) -> dict:
    """A working reader without the model: records the crop it got and returns READ."""
    seen: dict = {}

    def read_lines(data, crop):
        seen["crop"] = crop
        return receipt_reader.ReadReceipt([], date(2026, 11, 11), 41)

    async def build(lines, today, factory=None, purchased_on=None, items_printed=None):
        seen["purchased_on"] = purchased_on
        seen["items_printed"] = items_printed
        return READ

    monkeypatch.setattr(receipt_reader, "available", lambda: True)
    monkeypatch.setattr(receipt_reader, "read_lines", read_lines)
    monkeypatch.setattr(receipts, "build_receipt", build)
    return seen


def start(corners: str = WHOLE):
    return client.post("/receipts/scans", files={"image": JPEG}, data={"corners": corners})


def test_a_scan_answers_at_once_then_reads_in_the_background(reader):
    res = start()
    assert res.status_code == 202
    started = res.json()
    assert started["status"] == "reading" and started["receipt"] is None

    # TestClient runs the background task before handing back the response, so it's done.
    scan = client.get(f"/receipts/scans/{started['id']}").json()
    assert scan["status"] == "ready" and scan["error"] == ""
    assert scan["receipt"]["store"] == "Walmart"
    assert [line["name"] for line in scan["receipt"]["matched"]] == ["Milk"]
    assert reader["crop"] == [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert reader["purchased_on"] == date(2026, 11, 11)  # the date read off the receipt
    assert reader["items_printed"] == 41  # "# ITEMS SOLD 41", passed on to compare


def test_without_the_reader_the_scan_is_the_sample_receipt():
    scan_id = start().json()["id"]
    scan = client.get(f"/receipts/scans/{scan_id}").json()
    assert scan["status"] == "ready" and scan["receipt"]["sample"] is True


def test_a_read_that_fails_says_so(reader, monkeypatch):
    def broken(data, crop):
        raise RuntimeError("CUDA out of memory")

    monkeypatch.setattr(receipt_reader, "read_lines", broken)
    scan = client.get(f"/receipts/scans/{start().json()['id']}").json()
    assert scan["status"] == "failed"
    assert "Try again" in scan["error"] and "CUDA" not in scan["error"]


def test_a_bad_crop_is_refused_before_anything_is_stored(session_factory):
    res = start(json.dumps([[0, 0], [1, 0]]))
    assert res.status_code == 422
    with session_factory() as session:
        assert session.query(ReceiptScanRow).count() == 0


def test_someone_elses_scan_is_not_found(reader):
    scan_id = start().json()["id"]
    sign_in_as("someone-else")
    assert client.get(f"/receipts/scans/{scan_id}").status_code == 404
    assert client.post(f"/receipts/scans/{scan_id}/resolve").status_code == 404
    assert client.get("/receipts/scans/latest").status_code == 204


def test_latest_brings_back_the_newest_unresolved_scan_until_it_is_resolved(reader):
    assert client.get("/receipts/scans/latest").status_code == 204
    first = start().json()["id"]
    second = start().json()["id"]
    assert client.get("/receipts/scans/latest").json()["id"] == second

    assert client.post(f"/receipts/scans/{second}/resolve").status_code == 204
    assert client.get("/receipts/scans/latest").json()["id"] == first
    client.post(f"/receipts/scans/{first}/resolve")
    assert client.get("/receipts/scans/latest").status_code == 204


def test_a_scan_stuck_reading_after_a_restart_reports_failed(session_factory):
    with session_factory() as session:
        row = ReceiptScanRow(
            user_id=TEST_USER, created_at=datetime.now(UTC) - timedelta(minutes=10)
        )
        session.add(row)
        session.commit()
        scan_id = row.id
    scan = client.get(f"/receipts/scans/{scan_id}").json()
    assert scan["status"] == "failed" and "again" in scan["error"]


@pytest.fixture
def pushes(monkeypatch, session_factory) -> list:
    """Push is on and the user has two devices; one of them is gone. Records what was sent."""
    sent: list = []

    def send(device, payload, settings):
        sent.append((device.endpoint, payload))
        return device.endpoint != "https://push.example/gone"

    monkeypatch.setattr(receipts.notify, "send", send)
    monkeypatch.setattr(receipts, "get_settings", lambda: SimpleNamespace(push_enabled=True))
    with session_factory() as session:
        for endpoint in ("https://push.example/phone", "https://push.example/gone"):
            session.add(
                PushSubscriptionRow(user_id=TEST_USER, endpoint=endpoint, p256dh="k", auth="a")
            )
        session.commit()
    return sent


def ready_scan(session, polled_ago: timedelta) -> ReceiptScanRow:
    row = ReceiptScanRow(
        user_id=TEST_USER,
        status="ready",
        result=READ.model_dump(mode="json"),
        last_polled_at=datetime.now(UTC) - polled_ago,
    )
    session.add(row)
    session.commit()
    return row


def test_no_push_while_the_app_is_open_and_polling(pushes, session_factory):
    with session_factory() as session:
        receipts._push_ready(session, ready_scan(session, polled_ago=timedelta(seconds=2)))
    assert pushes == []


def test_a_push_when_the_app_is_closed_and_gone_devices_are_forgotten(pushes, session_factory):
    with session_factory() as session:
        row = ready_scan(session, polled_ago=timedelta(minutes=1))
        receipts._push_ready(session, row)
        endpoints = [d.endpoint for d in session.query(PushSubscriptionRow).all()]

    payload = pushes[0][1]
    assert payload["title"] == "Receipt ready to review"
    assert payload["body"] == "Walmart receipt: 2 items, 1 to check"
    assert payload["url"] == f"/app/scan/review?scan={row.id}"
    assert endpoints == ["https://push.example/phone"]
