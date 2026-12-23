
from database import init_db
import os
import json
import time
import secrets
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import requests
from flask import Flask, redirect, request, session, jsonify
from dotenv import load_dotenv
from database import save_play, get_play_count

from flask import Flask, redirect, request, session, jsonify, render_template
from database import (
    init_db,
    save_play,
    get_play_count,
    get_connection
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI")

TOKEN_FILE = Path("token.json")

SCOPE = "user-read-recently-played"

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1"


def save_token(token):
    TOKEN_FILE.write_text(json.dumps(token, indent=2))


def load_token():
    if TOKEN_FILE.exists():
        return json.loads(TOKEN_FILE.read_text())
    return None


def get_access_token():
    token = load_token()

    if not token:
        return None

    if time.time() < token["expires_at"]:
        return token["access_token"]

    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": token["refresh_token"],
        },
        auth=(CLIENT_ID, CLIENT_SECRET),
        timeout=15,
    )
    response.raise_for_status()

    refreshed = response.json()

    token["access_token"] = refreshed["access_token"]
    token["expires_at"] = time.time() + refreshed["expires_in"] - 60

    if "refresh_token" in refreshed:
        token["refresh_token"] = refreshed["refresh_token"]

    save_token(token)

    return token["access_token"]


@app.route("/")
def home():
    if not load_token():
        return redirect("/login")

    return render_template("index.html")


@app.route("/login")
def login():
    state = secrets.token_urlsafe(32)
    session["oauth_state"] = state

    params = {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
    }

    return redirect(f"{AUTH_URL}?{urlencode(params)}")


@app.route("/oauth/spotify/callback")
def callback():
    error = request.args.get("error")

    if error:
        return f"Spotify authorization failed: {error}", 400

    returned_state = request.args.get("state")
    saved_state = session.pop("oauth_state", None)

    if not saved_state or not returned_state:
        return "Missing OAuth state.", 400

    if not secrets.compare_digest(saved_state, returned_state):
        return "Invalid OAuth state.", 400

    code = request.args.get("code")

    if not code:
        return "Missing authorization code.", 400

    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
        },
        auth=(CLIENT_ID, CLIENT_SECRET),
        timeout=15,
    )
    response.raise_for_status()

    token = response.json()
    token["expires_at"] = time.time() + token["expires_in"] - 60

    save_token(token)

    return """
    <h1>Spotify Connected!</h1>
    <p>Your authorization was successful.</p>
    <a href="/test">Test listening history</a>
    """


@app.route("/test")
def test():
    access_token = get_access_token()

    if not access_token:
        return redirect("/login")

    response = requests.get(
        f"{API_URL}/me/player/recently-played",
        headers={
            "Authorization": f"Bearer {access_token}"
        },
        params={"limit": 5},
        timeout=15,
    )

    if not response.ok:
        return jsonify({
            "status": "error",
            "http_status": response.status_code,
            "details": response.text,
        }), response.status_code

    data = response.json()

    tracks = []

    for item in data["items"]:
        track = item["track"]

        tracks.append({
            "track": track["name"],
            "artists": [
                artist["name"]
                for artist in track["artists"]
            ],
            "album": track["album"]["name"],
            "played_at": item["played_at"],
        })

    return jsonify({
        "status": "success",
        "count": len(tracks),
        "tracks": tracks,
    })

@app.route("/sync-test")
def sync_test():
    access_token = get_access_token()

    if not access_token:
        return redirect("/login")

    response = requests.get(
        f"{API_URL}/me/player/recently-played",
        headers={
            "Authorization": f"Bearer {access_token}"
        },
        params={"limit": 5},
        timeout=15,
    )

    response.raise_for_status()

    items = response.json()["items"]

    saved = 0

    for item in items:
        if save_play(item):
            saved += 1

    return jsonify({
        "status": "success",
        "received": len(items),
        "new_records": saved,
        "total_records": get_play_count()
    })

@app.route("/api/stats")
def api_stats():
    with get_connection() as conn:

        overview = conn.execute("""
            SELECT
                COUNT(*) AS total_plays,
                COUNT(DISTINCT track_id) AS unique_tracks,
                MIN(played_at) AS first_play,
                MAX(played_at) AS last_play
            FROM play_history
        """).fetchone()

        top_artists = conn.execute("""
            SELECT
                a.artist_id,
                a.artist_name,
                COUNT(*) AS plays,
                (
                    -- Artist photos aren't stored, so use the cover of
                    -- their most played track.
                    SELECT t2.image_url
                    FROM track_artists ta2
                    JOIN tracks t2
                        ON t2.track_id = ta2.track_id
                    JOIN play_history p2
                        ON p2.track_id = t2.track_id
                    WHERE ta2.artist_id = a.artist_id
                    GROUP BY t2.track_id
                    ORDER BY COUNT(*) DESC, t2.track_name ASC
                    LIMIT 1
                ) AS image_url
            FROM play_history p
            JOIN track_artists ta
                ON p.track_id = ta.track_id
            JOIN artists a
                ON ta.artist_id = a.artist_id
            GROUP BY a.artist_id
            ORDER BY plays DESC, a.artist_name ASC
            LIMIT 5
        """).fetchall()

        top_tracks = conn.execute("""
            SELECT
                t.track_id,
                t.track_name,
                t.album_name,
                t.image_url,
                t.duration_ms,
                (
                    SELECT GROUP_CONCAT(a.artist_name, ', ')
                    FROM track_artists ta
                    JOIN artists a
                        ON a.artist_id = ta.artist_id
                    WHERE ta.track_id = t.track_id
                ) AS artists,
                COUNT(*) AS plays
            FROM play_history p
            JOIN tracks t
                ON p.track_id = t.track_id
            GROUP BY t.track_id
            ORDER BY plays DESC, t.track_name ASC
            LIMIT 5
        """).fetchall()

        top_albums = conn.execute("""
            SELECT
                t.album_name,
                MAX(t.image_url) AS image_url,
                COUNT(*) AS plays
            FROM play_history p
            JOIN tracks t
                ON p.track_id = t.track_id
            GROUP BY t.album_name
            ORDER BY plays DESC, t.album_name ASC
            LIMIT 5
        """).fetchall()

        return jsonify({
            "overview": dict(overview),
            "top_artists": [dict(row) for row in top_artists],
            "top_tracks": [dict(row) for row in top_tracks],
            "top_albums": [dict(row) for row in top_albums]
        })


@app.route("/api/history")
def api_history():
    try:
        limit = min(max(int(request.args.get("limit", 50)), 1), 200)
        offset = max(int(request.args.get("offset", 0)), 0)
    except ValueError:
        return jsonify({"error": "Invalid pagination"}), 400

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                t.track_id,
                t.track_name,
                t.album_name,
                t.image_url,
                t.duration_ms,
                p.played_at,

                GROUP_CONCAT(a.artist_name, ', ') AS artists

            FROM play_history p

            JOIN tracks t
                ON p.track_id = t.track_id

            LEFT JOIN track_artists ta
                ON t.track_id = ta.track_id

            LEFT JOIN artists a
                ON ta.artist_id = a.artist_id

            GROUP BY p.id

            ORDER BY p.played_at DESC

            LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()

        return jsonify({
            "history": [dict(row) for row in rows],
            "limit": limit,
            "offset": offset
        })


@app.route("/api/activity")
def api_activity():
    try:
        days = min(max(int(request.args.get("days", 30)), 1), 365)
    except ValueError:
        return jsonify({"error": "Invalid days"}), 400

    # Convert UTC timestamps to Indonesia Western Time (UTC+7).
    # Adjust this if you want a different local reporting timezone.
    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                date(played_at, '+7 hours') AS day,
                COUNT(*) AS plays
            FROM play_history

            WHERE date(played_at, '+7 hours') >=
                date('now', '+7 hours', ?)

            GROUP BY day
            ORDER BY day ASC
        """, (f"-{days - 1} days",)).fetchall()

        return jsonify({
            "days": days,
            "activity": [dict(row) for row in rows]
        })


def shift_month(first_of_month, offset):
    index = first_of_month.year * 12 + first_of_month.month - 1 + offset
    return date(index // 12, index % 12 + 1, 1)


def listening_by_hour():
    """Milliseconds listened, keyed by (local date, hour)."""
    # Spotify doesn't report how long you actually listened, only the track
    # and when it ended. A play can't be longer than the time since the
    # previous one ended, so skipped tracks are capped to that gap.
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                p.played_at,
                COALESCE(t.duration_ms, 0) AS duration_ms
            FROM play_history p
            JOIN tracks t
                ON p.track_id = t.track_id
            ORDER BY p.played_at
        """).fetchall()

    totals = {}
    previous_end = None

    for row in rows:
        end = datetime.fromisoformat(
            row["played_at"].replace("Z", "+00:00")
        ) + timedelta(hours=7)

        start = end - timedelta(milliseconds=row["duration_ms"])

        if previous_end and previous_end > start:
            start = previous_end

        previous_end = end

        # Split tracks that play across the hour.
        while start < end:
            next_hour = start.replace(
                minute=0, second=0, microsecond=0
            ) + timedelta(hours=1)

            stop = min(end, next_hour)
            key = (start.date(), start.hour)

            totals[key] = totals.get(key, 0) + (
                (stop - start) / timedelta(milliseconds=1)
            )

            start = stop

    return totals


@app.route("/api/hours")
def api_hours():
    # days=0 means all time.
    try:
        days = min(max(int(request.args.get("days", 1)), 0), 3650)
    except ValueError:
        return jsonify({"error": "Invalid days"}), 400

    today = (datetime.now(timezone.utc) + timedelta(hours=7)).date()
    first_day = today - timedelta(days=days - 1) if days else date.min

    hours = [0] * 24

    for (day, hour), ms in listening_by_hour().items():
        if day >= first_day:
            hours[hour] += ms

    return jsonify({
        "days": days,
        "minutes": [round(ms / 60000, 1) for ms in hours]
    })


@app.route("/api/minutes")
def api_minutes():
    listening = listening_by_hour()

    today = (datetime.now(timezone.utc) + timedelta(hours=7)).date()
    monday = today - timedelta(days=today.weekday())
    month = today.replace(day=1)

    # Each list holds the period start dates, oldest first, plus the end
    # of the current period.
    boundaries = {
        "day": [today + timedelta(days=i) for i in range(-13, 2)],
        "week": [monday + timedelta(weeks=i) for i in range(-11, 2)],
        "month": [shift_month(month, i) for i in range(-11, 2)],
        "year": [date(today.year + i, 1, 1) for i in range(-4, 2)],
    }

    return jsonify({
        period: [
            {
                "start": start.isoformat(),
                "minutes": round(sum(
                    ms for (day, _), ms in listening.items()
                    if start <= day < end
                ) / 60000, 1),
            }
            for start, end in zip(starts, starts[1:])
        ]
        for period, starts in boundaries.items()
    })


@app.route("/api/calendar")
def calendar_data():
    current_year = datetime.now().year

    try:
        year = int(request.args.get("year", current_year))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid year"}), 400

    if year < 2000 or year > current_year + 1:
        return jsonify({"error": "Year out of range"}), 400

    start_date = f"{year}-01-01"
    end_date = f"{year + 1}-01-01"

    conn = get_connection()

    rows = conn.execute("""
        SELECT
            date(played_at, '+7 hours') AS day,
            COUNT(*) AS plays
        FROM play_history
        WHERE date(played_at, '+7 hours') >= ?
          AND date(played_at, '+7 hours') < ?
        GROUP BY day
        ORDER BY day ASC
    """, (start_date, end_date)).fetchall()

    conn.close()

    days = {row["day"]: row["plays"] for row in rows}

    return jsonify({
        "year": year,
        "days": days,
        "total_plays": sum(days.values()),
        "active_days": len(days),
        "max_daily_plays": max(days.values(), default=0)
    })


if __name__ == "__main__":
    init_db()

    if not all([CLIENT_ID, CLIENT_SECRET, REDIRECT_URI, app.secret_key]):
        raise RuntimeError("Missing configuration in .env")

    app.run(
    host="127.0.0.1",
    port=8080,
    debug=False,
)
