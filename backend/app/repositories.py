from __future__ import annotations

from typing import Any

from .database import db, dumps, loads, now_iso, row_to_dict, rows_to_dicts


def get_or_create_user(phone: str) -> dict[str, Any]:
    clean_phone = phone.strip()
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (clean_phone,)).fetchone()
        if row:
            return row_to_dict(row) or {}
        now = now_iso()
        cursor = conn.execute(
            "INSERT INTO users (phone, created_at, updated_at) VALUES (?, ?, ?)",
            (clean_phone, now, now),
        )
        return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()) or {}


def get_user(user_id: int) -> dict[str, Any] | None:
    with db() as conn:
        return row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_or_create_session(user_id: int, context: dict[str, Any] | None = None, session_id: int | None = None) -> dict[str, Any]:
    context = context or {}
    with db() as conn:
        if session_id:
            row = conn.execute(
                "SELECT * FROM sessions WHERE id = ? AND user_id = ?",
                (session_id, user_id),
            ).fetchone()
            if row:
                update_session_context(conn, session_id, context)
                return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()) or {}

        row = conn.execute(
            """
            SELECT * FROM sessions
            WHERE user_id = ? AND status = 'active'
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if row:
            update_session_context(conn, row["id"], context)
            return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (row["id"],)).fetchone()) or {}

        now = now_iso()
        cursor = conn.execute(
            """
            INSERT INTO sessions (
              user_id, status, handoff_status, source_product_id, source_product_name,
              source_page, channel, entry, created_at, updated_at
            ) VALUES (?, 'active', 'none', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                context.get("source_product_id"),
                context.get("source_product_name"),
                context.get("source_page"),
                context.get("channel"),
                context.get("entry"),
                now,
                now,
            ),
        )
        return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (cursor.lastrowid,)).fetchone()) or {}


def create_session(user_id: int, context: dict[str, Any] | None = None, close_existing: bool = False) -> dict[str, Any]:
    context = context or {}
    with db() as conn:
        now = now_iso()
        if close_existing:
            conn.execute(
                "UPDATE sessions SET status = 'closed', updated_at = ? WHERE user_id = ? AND status = 'active'",
                (now, user_id),
            )
        cursor = conn.execute(
            """
            INSERT INTO sessions (
              user_id, status, handoff_status, source_product_id, source_product_name,
              source_page, channel, entry, created_at, updated_at
            ) VALUES (?, 'active', 'none', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                context.get("source_product_id"),
                context.get("source_product_name"),
                context.get("source_page"),
                context.get("channel"),
                context.get("entry"),
                now,
                now,
            ),
        )
        return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (cursor.lastrowid,)).fetchone()) or {}


def update_session_context(conn, session_id: int, context: dict[str, Any]) -> None:
    fields = ["source_product_id", "source_product_name", "source_page", "channel", "entry"]
    updates = {field: context.get(field) for field in fields if context.get(field)}
    if not updates:
        return
    set_sql = ", ".join(f"{key} = ?" for key in updates.keys())
    conn.execute(
        f"UPDATE sessions SET {set_sql}, updated_at = ? WHERE id = ?",
        (*updates.values(), now_iso(), session_id),
    )


def get_session(session_id: int) -> dict[str, Any] | None:
    with db() as conn:
        return row_to_dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone())


def add_message(
    session_id: int,
    sender_type: str,
    content: str | None = None,
    image_url: str | None = None,
    product_cards: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with db() as conn:
        now = now_iso()
        cursor = conn.execute(
            """
            INSERT INTO messages (
              session_id, sender_type, content, image_url, product_cards_json, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                sender_type,
                content,
                image_url,
                dumps(product_cards or []),
                dumps(metadata or {}),
                now,
            ),
        )
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return normalize_message(row_to_dict(conn.execute("SELECT * FROM messages WHERE id = ?", (cursor.lastrowid,)).fetchone()) or {})


def normalize_message(message: dict[str, Any]) -> dict[str, Any]:
    message["product_cards"] = loads(message.pop("product_cards_json", None), [])
    message["metadata"] = loads(message.pop("metadata_json", None), {})
    return message


def get_messages(session_id: int, limit: int = 80) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT * FROM messages
            WHERE session_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [normalize_message(row_to_dict(row) or {}) for row in rows]


def has_messages(session_id: int) -> bool:
    with db() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM messages WHERE session_id = ?", (session_id,)).fetchone()
        return bool(row["count"])


def update_intent(session_id: int, intent: str) -> None:
    with db() as conn:
        conn.execute("UPDATE sessions SET current_intent = ?, updated_at = ? WHERE id = ?", (intent, now_iso(), session_id))


def get_profile(user_id: int) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT p.*, e.evidence_text
            FROM user_profiles p
            LEFT JOIN profile_evidence e ON e.profile_id = p.id
            WHERE p.user_id = ?
            GROUP BY p.id
            ORDER BY p.updated_at DESC
            """,
            (user_id,),
        ).fetchall()
    return rows_to_dicts(rows)


def upsert_profile(user_id: int, key: str, value: str, evidence: str, message_id: int | None = None) -> dict[str, Any]:
    with db() as conn:
        now = now_iso()
        row = conn.execute(
            "SELECT * FROM user_profiles WHERE user_id = ? AND profile_key = ?",
            (user_id, key),
        ).fetchone()
        if row:
            profile_id = row["id"]
            conn.execute(
                """
                UPDATE user_profiles
                SET profile_value = ?, confidence = ?, source = 'conversation', updated_at = ?
                WHERE id = ?
                """,
                (value, 0.86, now, profile_id),
            )
        else:
            cursor = conn.execute(
                """
                INSERT INTO user_profiles (user_id, profile_key, profile_value, confidence, source, updated_at)
                VALUES (?, ?, ?, ?, 'conversation', ?)
                """,
                (user_id, key, value, 0.86, now),
            )
            profile_id = cursor.lastrowid
        if evidence:
            conn.execute(
                """
                INSERT INTO profile_evidence (profile_id, message_id, evidence_text, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (profile_id, message_id, evidence, now),
            )
        return row_to_dict(conn.execute("SELECT * FROM user_profiles WHERE id = ?", (profile_id,)).fetchone()) or {}


def log_tool(session_id: int, tool_name: str, input_data: Any, output_data: Any, summary: str, status: str = "success") -> None:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO tool_call_logs (session_id, tool_name, input_json, output_json, summary, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, tool_name, dumps(input_data), dumps(output_data), summary, status, now_iso()),
        )


def get_tool_logs(session_id: int, limit: int = 20) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT * FROM tool_call_logs
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    logs = rows_to_dicts(rows)
    for log in logs:
        log["input"] = loads(log.pop("input_json", None), {})
        log["output"] = loads(log.pop("output_json", None), {})
    return logs


def mark_handoff(session_id: int, reason: str) -> None:
    with db() as conn:
        now = now_iso()
        conn.execute(
            "UPDATE sessions SET handoff_status = 'pending', updated_at = ? WHERE id = ?",
            (now, session_id),
        )
        exists = conn.execute(
            "SELECT id FROM handoff_requests WHERE session_id = ? AND status = 'pending'",
            (session_id,),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO handoff_requests (session_id, reason, status, created_at) VALUES (?, ?, 'pending', ?)",
                (session_id, reason, now),
            )


def resolve_handoff(session_id: int) -> None:
    with db() as conn:
        now = now_iso()
        conn.execute(
            "UPDATE sessions SET handoff_status = 'resolved', updated_at = ? WHERE id = ? AND handoff_status = 'pending'",
            (now, session_id),
        )
        conn.execute(
            "UPDATE handoff_requests SET status = 'resolved', resolved_at = ? WHERE session_id = ? AND status = 'pending'",
            (now, session_id),
        )


def add_metric(session_id: int, response_time_ms: int, tool_count: int, handoff: bool, recommended_count: int) -> None:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO session_metrics (
              session_id, response_time_ms, tool_call_count, handoff_triggered,
              recommended_product_count, product_card_shown, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, response_time_ms, tool_count, int(handoff), recommended_count, int(recommended_count > 0), now_iso()),
        )


def log_risk(session_id: int | None, event_type: str, severity: str, description: str, message_id: int | None = None) -> None:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO risk_event_logs (session_id, event_type, severity, description, related_message_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, event_type, severity, description, message_id, now_iso()),
        )
