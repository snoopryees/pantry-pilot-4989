"""Login checks and per-user pantries. Tokens are signed with a local key, so no network is used."""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import auth
from app.main import app
from app.seed import seed
from tests.conftest import sign_in_as, sign_out

client = TestClient(app)

SUPABASE_URL = "https://example.supabase.co"
PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


def make_token(**overrides) -> str:
    claims = {
        "sub": "user-a",
        "aud": "authenticated",
        "iss": f"{SUPABASE_URL}/auth/v1",
        "exp": int(time.time()) + 3600,
        **overrides,
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="ES256", headers={"kid": "test"})


@pytest.fixture
def real_auth(monkeypatch):
    """Check tokens for real, against a fake Supabase project that publishes PRIVATE_KEY's half."""
    sign_out()
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url=SUPABASE_URL))
    jwks = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=PRIVATE_KEY.public_key())
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda _url: jwks)


def get_pantry(token: str | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get("/pantry", headers=headers)


def test_valid_token_is_accepted(real_auth):
    assert get_pantry(make_token()).status_code == 200


def test_a_token_issued_a_moment_ahead_of_our_clock_is_accepted(real_auth):
    # A computer clock a few seconds slow made fresh tokens "not yet valid" (iat in the future).
    assert get_pantry(make_token(iat=int(time.time()) + 5)).status_code == 200


def test_a_token_issued_far_in_the_future_is_still_refused(real_auth):
    assert get_pantry(make_token(iat=int(time.time()) + 3600)).status_code == 401


def test_missing_token_is_401(real_auth):
    res = get_pantry()
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": int(time.time()) - 60},  # expired
        {"aud": "anon"},  # not a signed-in user
        {"iss": "https://other.supabase.co/auth/v1"},  # another project
    ],
)
def test_bad_tokens_are_401(real_auth, overrides):
    assert get_pantry(make_token(**overrides)).status_code == 401


def test_token_signed_with_another_key_is_401(real_auth):
    other_key = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode(
        {
            "sub": "user-a",
            "aud": "authenticated",
            "iss": f"{SUPABASE_URL}/auth/v1",
            "exp": int(time.time()) + 3600,
        },
        other_key,
        algorithm="ES256",
    )
    assert get_pantry(forged).status_code == 401


def test_unsigned_token_is_401(real_auth):
    unsigned = jwt.encode({"sub": "user-a"}, key=None, algorithm="none")
    assert get_pantry(unsigned).status_code == 401


def test_without_supabase_url_requests_are_refused_not_let_through(monkeypatch):
    sign_out()
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url=""))
    assert get_pantry(make_token()).status_code == 503


def test_health_needs_no_login(real_auth):
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize(
    ("method", "path"), [("get", "/plan"), ("post", "/receipts"), ("post", "/pantry")]
)
def test_other_endpoints_need_login(real_auth, method, path):
    assert client.request(method, path).status_code == 401


def test_users_only_see_their_own_pantry():
    sign_in_as("user-a")
    item = client.post("/pantry", json={"name": "Milk", "storage": "fridge"}).json()

    sign_in_as("user-b")
    assert client.get("/pantry").json() == []
    client.post("/pantry", json={"name": "Eggs", "storage": "fridge"})

    sign_in_as("user-a")
    assert [i["id"] for i in client.get("/pantry").json()] == [item["id"]]


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("patch", "", {"note": "mine now"}),
        ("post", "/freeze", None),
        ("post", "/thaw", None),
        ("post", "/log", {"outcome": "tossed"}),
    ],
)
def test_users_cannot_change_someone_elses_item(method, suffix, body):
    sign_in_as("user-a")
    item = client.post("/pantry", json={"name": "Chicken thighs", "storage": "fridge"}).json()

    sign_in_as("user-b")
    res = client.request(method, f"/pantry/{item['id']}{suffix}", json=body)

    assert res.status_code == 404
    sign_in_as("user-a")
    assert client.get("/pantry").json() == [item]


def test_seed_only_fills_that_users_pantry(session_factory):
    sign_in_as("user-b")
    client.post("/pantry", json={"name": "Eggs", "storage": "fridge"})

    with session_factory() as session:
        assert seed(session, "user-a") > 0

    assert [i["name"] for i in client.get("/pantry").json()] == ["Eggs"]
