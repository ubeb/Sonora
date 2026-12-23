
import time
import logging
from datetime import datetime, timedelta, timezone

import requests

from app import get_access_token, API_URL
from database import save_play, get_latest_played_at, get_play_count


POLL_INTERVAL = 200
OVERLAP_SECONDS = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


def timestamp_to_ms(timestamp):
    dt = datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    )

    return int(dt.timestamp() * 1000)


def collect():
    access_token = get_access_token()

    if not access_token:
        logging.warning("Spotify not connected.")
        return

    latest = get_latest_played_at()

    params = {"limit": 50}

    if latest:
        latest_dt = datetime.fromisoformat(
            latest.replace("Z", "+00:00")
        )

        overlap = latest_dt - timedelta(
            seconds=OVERLAP_SECONDS
        )

        params["after"] = int(overlap.timestamp() * 1000)

    response = requests.get(
        f"{API_URL}/me/player/recently-played",
        headers={
            "Authorization": f"Bearer {access_token}"
        },
        params=params,
        timeout=20,
    )

    if response.status_code == 429:
        retry_after = int(
            response.headers.get("Retry-After", 10)
        )

        logging.warning(
            "Rate limited. Retry after %s seconds.",
            retry_after,
        )

        time.sleep(retry_after)
        return

    response.raise_for_status()

    items = response.json().get("items", [])

    saved = 0

    for item in items:
        if save_play(item):
            saved += 1

    logging.info(
        "Received: %s | New: %s | Total: %s",
        len(items),
        saved,
        get_play_count(),
    )


def main():
    logging.info("Spotify collector started.")

    while True:
        try:
            collect()

        except requests.RequestException as error:
            logging.error("Spotify request failed: %s", error)

        except Exception:
            logging.exception("Unexpected collector error")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
