"""Persistent fixed-window authentication limits for the local SQLite instance."""
import math

from fastapi import HTTPException

from app.services.auth import audit, digest, now


def limit(factory, category: str, value: str, maximum: int, seconds: int) -> None:
    key = digest(f"rate:{category}:{value}")
    current = now().timestamp()
    connection = factory.kw["bind"].raw_connection()
    retry = 0
    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute("DELETE FROM auth_rate_limits WHERE key_digest IN "
                       "(SELECT key_digest FROM auth_rate_limits WHERE expires_at <= ? LIMIT 100)", (current,))
        row = cursor.execute("SELECT attempts, expires_at FROM auth_rate_limits WHERE key_digest = ?", (key,)).fetchone()
        if row and row[1] > current:
            if row[0] >= maximum:
                retry = max(1, math.ceil(row[1] - current))
            else:
                cursor.execute("UPDATE auth_rate_limits SET attempts = attempts + 1 WHERE key_digest = ?", (key,))
        else:
            cursor.execute("INSERT INTO auth_rate_limits (key_digest, attempts, window_started_at, expires_at) "
                           "VALUES (?, 1, ?, ?) ON CONFLICT(key_digest) DO UPDATE SET "
                           "attempts=1, window_started_at=excluded.window_started_at, expires_at=excluded.expires_at",
                           (key, current, current + seconds))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    if retry:
        with factory.begin() as db:
            audit(db, "AUTH_RATE_LIMIT", "DENIED", metadata={"category": category})
        raise HTTPException(429, "Too many authentication attempts. Try again later.",
                            headers={"Retry-After": str(retry)})
