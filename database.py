
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "spotify.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_connection() as conn:

        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tracks (
            track_id TEXT PRIMARY KEY,
            track_name TEXT NOT NULL,
            album_name TEXT,
            duration_ms INTEGER,
            image_url TEXT
        );

        CREATE TABLE IF NOT EXISTS artists (
            artist_id TEXT PRIMARY KEY,
            artist_name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS track_artists (
            track_id TEXT NOT NULL,
            artist_id TEXT NOT NULL,

            PRIMARY KEY (track_id, artist_id),

            FOREIGN KEY (track_id)
                REFERENCES tracks(track_id),

            FOREIGN KEY (artist_id)
                REFERENCES artists(artist_id)
        );

        CREATE TABLE IF NOT EXISTS play_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            track_id TEXT NOT NULL,
            played_at TEXT NOT NULL,

            FOREIGN KEY (track_id)
                REFERENCES tracks(track_id),

            UNIQUE(track_id, played_at)
        );

        CREATE INDEX IF NOT EXISTS idx_played_at
        ON play_history(played_at);
        """)


def save_play(item):
    track = item["track"]

    track_id = track["id"]

    if not track_id:
        return False

    with get_connection() as conn:

        conn.execute("""
            INSERT INTO tracks (
                track_id,
                track_name,
                album_name,
                duration_ms,
                image_url
            )
            VALUES (?, ?, ?, ?, ?)

            ON CONFLICT(track_id) DO UPDATE SET
                track_name = excluded.track_name,
                album_name = excluded.album_name,
                duration_ms = excluded.duration_ms,
                image_url = excluded.image_url
        """, (
            track_id,
            track["name"],
            track["album"]["name"],
            track["duration_ms"],
            (
                track["album"]["images"][0]["url"]
                if track["album"]["images"]
                else None
            )
        ))

        for artist in track["artists"]:

            artist_id = artist["id"]

            if not artist_id:
                continue

            conn.execute("""
                INSERT OR IGNORE INTO artists (
                    artist_id,
                    artist_name
                )
                VALUES (?, ?)
            """, (
                artist_id,
                artist["name"]
            ))

            conn.execute("""
                INSERT OR IGNORE INTO track_artists (
                    track_id,
                    artist_id
                )
                VALUES (?, ?)
            """, (
                track_id,
                artist_id
            ))

        cursor = conn.execute("""
            INSERT OR IGNORE INTO play_history (
                track_id,
                played_at
            )
            VALUES (?, ?)
        """, (
            track_id,
            item["played_at"]
        ))

        return cursor.rowcount > 0


def get_latest_played_at():
    with get_connection() as conn:
        row = conn.execute("""
            SELECT MAX(played_at) AS latest
            FROM play_history
        """).fetchone()

        return row["latest"]


def get_play_count():
    with get_connection() as conn:
        row = conn.execute("""
            SELECT COUNT(*) AS total
            FROM play_history
        """).fetchone()

        return row["total"]
