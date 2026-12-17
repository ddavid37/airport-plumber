"""Users, roles and saved research, in PostgreSQL (tables in backend/db/schema.sql).

Every function takes an open connection, so the API and the tests decide where it points.
A user can only reach their own conversations: each query filters by user_id.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

ROLES = ("viewer", "analyst", "admin")
TITLE_CHARS = 80


@dataclass
class User:
    id: str
    email: str
    name: str | None
    role: str
    disabled: bool = False

    def can_save(self) -> bool:
        return self.role in ("analyst", "admin")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def upsert_user(conn: psycopg.Connection, uid: str, email: str, name: str | None, admin: bool) -> User:
    """Create the user on first sign-in (analyst, or admin when listed in ADMIN_EMAILS); update last_seen."""
    row = conn.execute(
        "INSERT INTO app_users (id, email, name, role) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email, name = COALESCE(EXCLUDED.name, app_users.name), "
        "last_seen = now(), role = CASE WHEN %s THEN 'admin' ELSE app_users.role END "
        "RETURNING id, email, name, role, disabled",
        (uid, email, name, "admin" if admin else "analyst", admin)).fetchone()
    conn.commit()
    return User(str(row[0]), row[1], row[2], row[3], row[4])


def list_users(conn: psycopg.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT u.id, u.email, u.name, u.role, u.disabled, u.created_at, u.last_seen, "
        "(SELECT count(*) FROM conversations c WHERE c.user_id = u.id) "
        "FROM app_users u ORDER BY u.last_seen DESC").fetchall()
    keys = ["id", "email", "name", "role", "disabled", "created_at", "last_seen", "conversations"]
    return [{**dict(zip(keys, r)), "id": str(r[0]), "created_at": r[5].isoformat(), "last_seen": r[6].isoformat()} for r in rows]


def update_user(conn: psycopg.Connection, uid: str, role: str | None = None, disabled: bool | None = None) -> dict[str, Any] | None:
    """Change a user's role or disabled flag; returns the old and new values, or None if no such user."""
    if role is not None and role not in ROLES:
        raise ValueError(f"Unknown role {role}")
    old = conn.execute("SELECT role, disabled FROM app_users WHERE id = %s", (uid,)).fetchone()
    if not old:
        return None
    conn.execute("UPDATE app_users SET role = COALESCE(%s, role), disabled = COALESCE(%s, disabled) WHERE id = %s",
                 (role, disabled, uid))
    conn.commit()
    return {"before": {"role": old[0], "disabled": old[1]},
            "after": {"role": role or old[0], "disabled": old[1] if disabled is None else disabled}}


def save_turn(conn: psycopg.Connection, user_id: str, conversation_id: str | None, question: str,
              answer: str, meta: dict[str, Any]) -> str:
    """Store a question and its answer; start a conversation when none is given (or it isn't the user's)."""
    cid = None
    if conversation_id:
        row = conn.execute("SELECT id FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id)).fetchone()
        cid = row and row[0]
    if not cid:
        cid = conn.execute("INSERT INTO conversations (user_id, title) VALUES (%s, %s) RETURNING id",
                           (user_id, question.strip()[:TITLE_CHARS] or "Untitled")).fetchone()[0]
    conn.execute("INSERT INTO messages (conversation_id, role, content) VALUES (%s, 'user', %s)", (cid, question))
    conn.execute("INSERT INTO messages (conversation_id, role, content, meta) VALUES (%s, 'assistant', %s, %s)",
                 (cid, answer, Jsonb(meta)))
    conn.execute("UPDATE conversations SET updated_at = now() WHERE id = %s", (cid,))
    conn.commit()
    return str(cid)


def list_conversations(conn: psycopg.Connection, user_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id, title, updated_at FROM conversations WHERE user_id = %s "
                        "ORDER BY updated_at DESC LIMIT 100", (user_id,)).fetchall()
    return [{"id": str(r[0]), "title": r[1], "updated_at": r[2].isoformat()} for r in rows]


def get_conversation(conn: psycopg.Connection, user_id: str, cid: str) -> dict[str, Any] | None:
    head = conn.execute("SELECT id, title FROM conversations WHERE id = %s AND user_id = %s", (cid, user_id)).fetchone()
    if not head:
        return None
    rows = conn.execute("SELECT role, content, meta FROM messages WHERE conversation_id = %s ORDER BY id", (cid,)).fetchall()
    return {"id": str(head[0]), "title": head[1], "messages": [{"role": r[0], "content": r[1], "meta": r[2]} for r in rows]}


def delete_conversations(conn: psycopg.Connection, user_id: str, cid: str | None = None) -> int:
    """Delete one of the user's conversations, or all of them when cid is None."""
    if cid:
        n = conn.execute("DELETE FROM conversations WHERE id = %s AND user_id = %s", (cid, user_id)).rowcount
    else:
        n = conn.execute("DELETE FROM conversations WHERE user_id = %s", (user_id,)).rowcount
    conn.commit()
    return n
