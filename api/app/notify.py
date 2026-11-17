"""Daily push notification: "2 items are past best-before", even when the app is closed.

Run once a day by a scheduler (see .github/workflows/notify.yml):

    python -m app.notify            # send today's notifications
    python -m app.notify --dry-run  # only print who would get one
    python -m app.notify --again you@example.com  # resend to one user today, for testing
    python -m app.notify --keys     # print a new VAPID key pair for api/.env

Each user with at least one past-date item gets one notification on each of their devices. Food in
the freezer doesn't count, like the in-app prompt (`expiredItems` in web/src/lib/usePantry.js).
Running it twice in a day doesn't send twice. Devices the push service says are gone are removed.
"""

import argparse
import base64
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import PantryItemRow, PushSubscriptionRow, SessionLocal
from app.seed import find_user_id

log = logging.getLogger("app.notify")

# Shown with the notification, so later ones replace it instead of piling up.
TAG = "past-best-before"
MAX_NAMES = 3


@dataclass
class PastDate:
    """One user's food past its best-before date, oldest first."""

    user_id: str
    names: list[str]


def past_best_before(session: Session, today: date) -> list[PastDate]:
    """Users with a push device and at least one pantry item past its best-before date.

    Used, tossed and frozen items don't count, and nor do items with no date.
    """
    subscribed = select(PushSubscriptionRow.user_id).distinct()
    rows = session.execute(
        select(PantryItemRow.user_id, PantryItemRow.name)
        .where(
            PantryItemRow.user_id.in_(subscribed),
            PantryItemRow.removed_at.is_(None),
            PantryItemRow.storage != "freezer",
            PantryItemRow.best_before < today,
        )
        .order_by(PantryItemRow.user_id, PantryItemRow.best_before, func.lower(PantryItemRow.name))
    )
    users: dict[str, PastDate] = {}
    for user_id, name in rows:
        users.setdefault(user_id, PastDate(user_id, [])).names.append(name)
    return list(users.values())


def message(names: list[str]) -> dict[str, str]:
    """The notification's text. Best-before is guidance, so it asks rather than tells."""
    count = len(names)
    title = f"{count} item{'s are' if count != 1 else ' is'} past best-before"
    shown = names[:MAX_NAMES]
    if count > MAX_NAMES:
        listed = f"{', '.join(shown)} and {count - MAX_NAMES} more"
    elif count > 1:
        listed = f"{', '.join(shown[:-1])} and {shown[-1]}"
    else:
        listed = shown[0]
    return {
        "title": title,
        "body": f"{listed}. Tap to throw away or keep what's still good.",
        "tag": TAG,
        # Opens the app with the past best-before prompt showing (ExpiredFoodPrompt.jsx).
        "url": "/app?check=expired",
        "count": count,
    }


def today_for(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.notify_timezone)).date()


def send(subscription: PushSubscriptionRow, payload: dict, settings: Settings) -> bool:
    """Push to one device. False means the device is gone and its row should be removed."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=json.dumps(payload),
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=12 * 60 * 60,
            timeout=10,
        )
    except WebPushException as err:
        status = err.response.status_code if err.response is not None else None
        if status in (404, 410):
            return False
        log.warning("Push to one device failed (%s): %s", status, err)
    return True


def run(
    session: Session,
    settings: Settings,
    today: date,
    *,
    dry_run: bool = False,
    again_for: str | None = None,
) -> int:
    """Send today's notifications. Returns how many devices were sent to.

    `again_for` (a user id) sends only to that user, even if they were already told today.
    """
    sent = 0
    for user in past_best_before(session, today):
        if again_for is not None and user.user_id != again_for:
            continue
        payload = message(user.names)
        query = select(PushSubscriptionRow).where(PushSubscriptionRow.user_id == user.user_id)
        if again_for is None:
            query = query.where(
                (PushSubscriptionRow.last_notified_on.is_(None))
                | (PushSubscriptionRow.last_notified_on < today)
            )
        devices = session.scalars(query).all()
        for device in devices:
            if dry_run:
                print(f"{user.user_id}: {payload['title']}")
                continue
            if send(device, payload, settings):
                device.last_notified_on = today
                sent += 1
            else:
                session.delete(device)
            session.commit()
    return sent


def new_keys() -> tuple[str, str]:
    """A VAPID key pair as (public, private), both base64url like browsers and pywebpush want."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64(public), b64(key.private_numbers().private_value.to_bytes(32, "big"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print, don't send")
    parser.add_argument("--keys", action="store_true", help="print a new VAPID key pair")
    parser.add_argument(
        "--again",
        metavar="USER",
        help="email or Supabase user id: send to only this user, even if already sent today",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    if args.keys:
        public, private = new_keys()
        print(f"VAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}")
        return

    settings = get_settings()
    if not settings.push_enabled and not args.dry_run:
        raise SystemExit("Set VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY in api/.env first.")
    with SessionLocal() as session:
        again_for = None
        if args.again:
            again_for = find_user_id(session, args.again)
            if again_for is None:
                raise SystemExit(f"No user {args.again!r}. Check the email they signed up with.")
        sent = run(
            session, settings, today_for(settings), dry_run=args.dry_run, again_for=again_for
        )
    log.info("Sent %d notification(s)", sent)


if __name__ == "__main__":
    main()
