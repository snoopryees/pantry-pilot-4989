from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import notify
from app.config import Settings
from app.db import PantryItemRow, PushSubscriptionRow
from app.main import app
from tests.conftest import TEST_USER, sign_in_as

client = TestClient(app)

TODAY = date(2026, 11, 17)
DEVICE = {
    "endpoint": "https://push.example.test/device-1",
    "expirationTime": None,
    "keys": {"p256dh": "BPublicKey", "auth": "secret"},
}
SETTINGS = Settings(vapid_public_key="pub", vapid_private_key="priv")


@pytest.fixture
def push_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routers.me.get_settings", lambda: SETTINGS)


def subscriptions(session_factory) -> list[PushSubscriptionRow]:
    with session_factory() as session:
        return list(session.scalars(select(PushSubscriptionRow)))


# --- Endpoints ---


def test_key_is_503_when_push_isnt_set_up(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.routers.me.get_settings", lambda: Settings(vapid_public_key=""))
    assert client.get("/me/push/key").status_code == 503


def test_key_comes_back(push_on):
    assert client.get("/me/push/key").json() == {"publicKey": "pub"}


def test_subscribe_saves_the_device(session_factory):
    assert client.post("/me/push", json=DEVICE).status_code == 204

    [row] = subscriptions(session_factory)
    assert (row.user_id, row.endpoint, row.p256dh, row.auth) == (
        TEST_USER,
        DEVICE["endpoint"],
        "BPublicKey",
        "secret",
    )


def test_subscribing_again_updates_the_same_row(session_factory):
    client.post("/me/push", json=DEVICE)
    client.post("/me/push", json={**DEVICE, "keys": {"p256dh": "BNew", "auth": "new"}})

    [row] = subscriptions(session_factory)
    assert (row.p256dh, row.auth) == ("BNew", "new")


def test_a_shared_device_moves_to_the_new_user(session_factory):
    client.post("/me/push", json=DEVICE)
    sign_in_as("someone-else")
    client.post("/me/push", json=DEVICE)

    [row] = subscriptions(session_factory)
    assert row.user_id == "someone-else"


def test_rejects_a_non_https_endpoint_or_missing_keys():
    for body in ({**DEVICE, "endpoint": "http://evil.test/x"}, {"endpoint": DEVICE["endpoint"]}):
        assert client.post("/me/push", json=body).status_code == 422, body


def test_unsubscribe_removes_only_your_own_device(session_factory):
    client.post("/me/push", json=DEVICE)
    sign_in_as("someone-else")
    assert (
        client.request("DELETE", "/me/push", json={"endpoint": DEVICE["endpoint"]}).status_code
        == 204
    )
    assert len(subscriptions(session_factory)) == 1

    sign_in_as(TEST_USER)
    client.request("DELETE", "/me/push", json={"endpoint": DEVICE["endpoint"]})
    assert subscriptions(session_factory) == []


# --- Daily job ---


def add_item(session, name, best_before, user_id=TEST_USER, **fields):
    session.add(
        PantryItemRow(
            user_id=user_id,
            name=name,
            storage=fields.pop("storage", "fridge"),
            best_before=best_before,
            source="manual",
            **fields,
        )
    )


def add_device(session, user_id=TEST_USER, endpoint=DEVICE["endpoint"], **fields):
    session.add(
        PushSubscriptionRow(user_id=user_id, endpoint=endpoint, p256dh="k", auth="a", **fields)
    )


def test_picks_only_open_unfrozen_items_past_their_date(session_factory):
    yesterday = TODAY - timedelta(days=1)
    with session_factory() as session:
        add_device(session)
        add_item(session, "Spinach", TODAY - timedelta(days=3))
        add_item(session, "Milk", yesterday)
        add_item(session, "Yogurt", TODAY)  # best before today: not past yet
        add_item(session, "Rice", None)  # no date
        add_item(session, "Peas", yesterday, storage="freezer")
        add_item(session, "Bread", yesterday, removed_at=datetime.now(UTC))  # used or tossed
        add_item(session, "Cheese", yesterday, user_id="no-device")  # nobody to tell
        session.commit()

        users = notify.past_best_before(session, TODAY)

    assert [(u.user_id, u.names) for u in users] == [(TEST_USER, ["Spinach", "Milk"])]


@pytest.mark.parametrize(
    ("names", "title", "body"),
    [
        (["Milk"], "1 item is past best-before", "Milk."),
        (["Milk", "Eggs"], "2 items are past best-before", "Milk and Eggs."),
        (["A", "B", "C", "D", "E"], "5 items are past best-before", "A, B, C and 2 more."),
    ],
)
def test_message(names, title, body):
    payload = notify.message(names)
    assert payload["title"] == title
    assert payload["body"].startswith(body)
    assert payload["url"] == "/app?check=expired"
    assert "safe" not in payload["body"].lower()


def test_run_sends_once_a_day_and_drops_gone_devices(session_factory, monkeypatch):
    sent: list[str] = []

    def fake_send(device, payload, settings):
        sent.append(device.endpoint)
        return device.endpoint != "https://push.example.test/gone"

    monkeypatch.setattr(notify, "send", fake_send)
    with session_factory() as session:
        add_device(session)
        add_device(session, endpoint="https://push.example.test/gone")
        add_item(session, "Milk", TODAY - timedelta(days=1))
        session.commit()

        assert notify.run(session, SETTINGS, TODAY) == 1
        assert notify.run(session, SETTINGS, TODAY) == 0  # already told today
        assert notify.run(session, SETTINGS, TODAY + timedelta(days=1)) == 1

    assert sent.count(DEVICE["endpoint"]) == 2
    assert sent.count("https://push.example.test/gone") == 1
    assert [row.endpoint for row in subscriptions(session_factory)] == [DEVICE["endpoint"]]


def test_again_resends_today_to_only_that_user(session_factory, monkeypatch):
    sent: list[str] = []
    monkeypatch.setattr(
        notify, "send", lambda device, payload, settings: sent.append(device.user_id) or True
    )
    with session_factory() as session:
        add_device(session, last_notified_on=TODAY)
        add_device(session, user_id="teammate", endpoint="https://push.example.test/2")
        add_item(session, "Milk", TODAY - timedelta(days=1))
        add_item(session, "Eggs", TODAY - timedelta(days=1), user_id="teammate")
        session.commit()

        assert notify.run(session, SETTINGS, TODAY, again_for=TEST_USER) == 1

    assert sent == [TEST_USER]


def test_send_reports_a_gone_device(monkeypatch):
    from pywebpush import WebPushException

    class Gone:
        status_code = 410

    def fake_webpush(**kwargs):
        raise WebPushException("gone", response=Gone())

    monkeypatch.setattr("pywebpush.webpush", fake_webpush)
    row = PushSubscriptionRow(endpoint="https://x.test", p256dh="k", auth="a")
    assert notify.send(row, {}, SETTINGS) is False


def test_new_keys_are_the_sizes_browsers_expect():
    public, private = notify.new_keys()
    assert public.startswith("B") and len(public) == 87  # 65 bytes, uncompressed P-256 point
    assert len(private) == 43  # 32 bytes
