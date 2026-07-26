from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import os

AGENT_BACKEND = os.getenv("AGENT_BACKEND", "default")
if AGENT_BACKEND == "langgraph":
    from .langgraph_agent import build_agent_panel, build_opening_message, handle_user_message
else:
    from .agent import build_agent_panel, build_opening_message, handle_user_message
from .database import db, init_db, loads, now_iso, row_to_dict, rows_to_dicts
from .repositories import (
    add_message,
    create_session,
    get_messages,
    get_or_create_session,
    get_or_create_user,
    get_session,
    get_tool_logs,
    has_messages,
    mark_handoff,
    resolve_handoff,
)
from .schemas import ConsentRequest, EmbedInitRequest, HumanReplyRequest, LoginRequest, QualityReviewRequest, SendMessageRequest

BASE_DIR = Path(".")
UPLOAD_DIR = Path("C:/beauty_agent_data/uploads")
STATIC_DIR = Path("static")
WEB_DIR = Path("web")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)
WEB_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Beauty Sales Agent Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _ensure_opening(session: dict[str, Any]) -> None:
    if not has_messages(session["id"]):
        add_message(session["id"], "assistant", build_opening_message(session.get("source_product_name")))


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    user = get_or_create_user(payload.phone)
    session = get_or_create_session(user["id"])
    _ensure_opening(session)
    return {
        "user": user,
        "session": get_session(session["id"]),
        "messages": get_messages(session["id"]),
        "agent_panel": build_agent_panel(session["id"]),
    }


@app.post("/api/embed/sessions/init")
def embed_init(payload: EmbedInitRequest) -> dict[str, Any]:
    phone = payload.phone or payload.user_id or "guest"
    user = get_or_create_user(phone)
    context = payload.model_dump(exclude_none=True)
    session = get_or_create_session(user["id"], context=context, session_id=payload.session_id)
    _ensure_opening(session)
    return {
        "session_id": session["id"],
        "user_id": user["id"],
        "is_new_session": len(get_messages(session["id"])) <= 1,
        "handoff_status": session["handoff_status"],
        "opening_message": build_opening_message(session.get("source_product_name")),
        "source_product": {
            "id": session.get("source_product_id"),
            "name": session.get("source_product_name"),
        },
    }


@app.get("/api/embed/sessions/{session_id}/state")
def embed_state(session_id: int) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    messages = get_messages(session_id)
    return {
        "session": session,
        "handoff_status": session["handoff_status"],
        "latest_message": messages[-1] if messages else None,
        "agent_panel": build_agent_panel(session_id),
        "should_poll_human_replies": session["handoff_status"] == "pending",
    }


@app.get("/api/sessions/current")
def current_session(phone: str) -> dict[str, Any]:
    user = get_or_create_user(phone)
    session = get_or_create_session(user["id"])
    _ensure_opening(session)
    return {"user": user, "session": get_session(session["id"])}


@app.post("/api/sessions/new")
def new_session(payload: EmbedInitRequest) -> dict[str, Any]:
    phone = payload.phone or payload.user_id
    if not phone:
        raise HTTPException(status_code=400, detail="需要手机号或用户 ID")
    user = get_or_create_user(phone)
    session = create_session(user["id"], context=payload.model_dump(exclude_none=True), close_existing=True)
    _ensure_opening(session)
    return {
        "user": user,
        "session": get_session(session["id"]),
        "messages": get_messages(session["id"]),
        "agent_panel": build_agent_panel(session["id"]),
    }


@app.get("/api/sessions/{session_id}/messages")
def list_messages(session_id: int) -> list[dict[str, Any]]:
    if not get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return get_messages(session_id)


@app.post("/api/sessions/{session_id}/messages")
async def send_message(session_id: int, payload: SendMessageRequest) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    user_message = add_message(session_id, "user", payload.content, payload.image_url)
    result = await handle_user_message(session_id, user_message["id"], payload.content, payload.image_url)
    return {
        "user_message": user_message,
        "assistant_message": result.get("message"),
        "handoff": result.get("handoff", False),
        "messages": get_messages(session_id),
        "agent_panel": build_agent_panel(session_id),
    }


@app.post("/api/sessions/{session_id}/images")
async def upload_image(session_id: int, file: UploadFile = File(...)) -> dict[str, str]:
    if not get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    suffix = Path(file.filename or "upload.png").suffix or ".png"
    name = f"{uuid4().hex}{suffix}"
    target = UPLOAD_DIR / name
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片不能超过 5MB")
    target.write_bytes(content)
    return {"image_url": f"/uploads/{name}"}


@app.get("/api/sessions/{session_id}/agent-panel")
def agent_panel(session_id: int) -> dict[str, Any]:
    if not get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return build_agent_panel(session_id)


@app.get("/api/sessions/{session_id}/human-replies")
def human_replies(session_id: int) -> list[dict[str, Any]]:
    return [message for message in get_messages(session_id) if message["sender_type"] in {"human", "assistant"}]


@app.get("/api/products")
def products() -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM products ORDER BY category, id").fetchall())


@app.get("/api/products/{product_id}")
def product_detail(product_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    product = row_to_dict(row)
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    return product


@app.get("/api/knowledge/search")
def knowledge_search(q: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT id, title, category, content, risk_level
            FROM knowledge_articles
            WHERE title LIKE ? OR category LIKE ? OR content LIKE ?
            LIMIT 20
            """,
            (f"%{q}%", f"%{q}%", f"%{q}%"),
        ).fetchall()
    return rows_to_dicts(rows)


@app.get("/api/admin/products")
def admin_products() -> list[dict[str, Any]]:
    return products()


@app.get("/api/admin/sessions")
def admin_sessions() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT s.*, u.phone
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            ORDER BY s.updated_at DESC
            LIMIT 80
            """
        ).fetchall()
    return rows_to_dicts(rows)


@app.get("/api/admin/handoffs")
def admin_handoffs() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT h.*, s.current_intent, u.phone
            FROM handoff_requests h
            JOIN sessions s ON s.id = h.session_id
            JOIN users u ON u.id = s.user_id
            ORDER BY h.created_at DESC
            LIMIT 80
            """
        ).fetchall()
    return rows_to_dicts(rows)


@app.get("/api/admin/sessions/{session_id}")
def admin_session_detail(session_id: int) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"session": session, "messages": get_messages(session_id), "agent_panel": build_agent_panel(session_id)}


@app.post("/api/admin/sessions/{session_id}/human-replies")
def admin_human_reply(session_id: int, payload: HumanReplyRequest) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    with db() as conn:
        conn.execute(
            "INSERT INTO human_replies (session_id, content, created_at) VALUES (?, ?, ?)",
            (session_id, payload.content, now_iso()),
        )
    message = add_message(session_id, "human", payload.content)
    resolve_handoff(session_id)
    return {"message": message}


@app.get("/api/admin/tool-logs")
def admin_tool_logs(session_id: int | None = None) -> list[dict[str, Any]]:
    if session_id:
        return get_tool_logs(session_id, 50)
    with db() as conn:
        rows = conn.execute("SELECT * FROM tool_call_logs ORDER BY id DESC LIMIT 100").fetchall()
    logs = rows_to_dicts(rows)
    for log in logs:
        log["input"] = loads(log.pop("input_json", None), {})
        log["output"] = loads(log.pop("output_json", None), {})
    return logs


@app.get("/api/admin/user-profiles")
def admin_user_profiles() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT p.*, u.phone
            FROM user_profiles p
            JOIN users u ON u.id = p.user_id
            ORDER BY p.updated_at DESC
            """
        ).fetchall()
    return rows_to_dicts(rows)


@app.get("/api/admin/session-metrics")
def admin_session_metrics() -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM session_metrics ORDER BY id DESC LIMIT 100").fetchall())


@app.get("/api/admin/risk-events")
def admin_risk_events() -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM risk_event_logs ORDER BY id DESC LIMIT 100").fetchall())


@app.post("/api/admin/sessions/{session_id}/quality-review")
def admin_quality_review(session_id: int, payload: QualityReviewRequest) -> dict[str, str]:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO quality_review_records (session_id, reviewer, score, issue_type, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, payload.reviewer, payload.score, payload.issue_type, payload.comment, now_iso()),
        )
    return {"status": "ok"}


@app.get("/api/admin/quality-reviews")
def admin_quality_reviews() -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM quality_review_records ORDER BY id DESC LIMIT 100").fetchall())


@app.get("/api/admin/agent-config-versions")
def admin_agent_versions() -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM agent_config_versions ORDER BY id DESC").fetchall())


@app.get("/api/privacy/consents")
def privacy_consents(user_id: int) -> list[dict[str, Any]]:
    with db() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM privacy_consents WHERE user_id = ? ORDER BY id DESC", (user_id,)).fetchall())


@app.post("/api/privacy/consents")
def grant_consent(payload: ConsentRequest) -> dict[str, str]:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO privacy_consents (user_id, consent_type, consent_version, granted, granted_at, source)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (payload.user_id, payload.consent_type, payload.consent_version, int(payload.granted), now_iso(), payload.source),
        )
    return {"status": "ok"}


@app.post("/api/privacy/consents/revoke")
def revoke_consent(payload: ConsentRequest) -> dict[str, str]:
    with db() as conn:
        conn.execute(
            """
            UPDATE privacy_consents
            SET granted = 0, revoked_at = ?
            WHERE user_id = ? AND consent_type = ? AND revoked_at IS NULL
            """,
            (now_iso(), payload.user_id, payload.consent_type),
        )
    return {"status": "ok"}


@app.post("/api/admin/sessions/{session_id}/handoff")
def force_handoff(session_id: int) -> dict[str, str]:
    if not get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    mark_handoff(session_id, "后台手动转人工")
    return {"status": "pending"}


app.mount("/app", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
